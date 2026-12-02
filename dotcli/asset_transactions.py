from __future__ import annotations

import errno
import os
import shutil
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


@dataclass(frozen=True)
class PathSnapshot:
    kind: str
    mode: int = 0
    data: bytes = b""
    link_target: str = ""
    children: tuple[tuple[str, "PathSnapshot"], ...] = ()

    @classmethod
    def capture(cls, path: Path) -> "PathSnapshot":
        if path.is_symlink():
            info = path.lstat()
            return cls(
                kind="symlink",
                mode=stat.S_IMODE(info.st_mode),
                link_target=os.readlink(path),
            )
        if not path.exists():
            return cls(kind="absent")
        info = path.stat()
        mode = stat.S_IMODE(info.st_mode)
        if path.is_file():
            return cls(kind="file", mode=mode, data=path.read_bytes())
        if path.is_dir():
            children = tuple(
                (child.name, cls.capture(child))
                for child in sorted(path.iterdir(), key=lambda item: item.name)
            )
            return cls(kind="directory", mode=mode, children=children)
        raise ValueError(f"Unsupported filesystem object for transaction: {path}")

    def restore(self, path: Path) -> None:
        _remove_path(path)
        if self.kind == "absent":
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        if self.kind == "symlink":
            path.symlink_to(self.link_target)
            return
        if self.kind == "file":
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
                stream.write(self.data)
            os.chmod(path, self.mode)
            return
        if self.kind == "directory":
            path.mkdir(parents=True, exist_ok=True)
            os.chmod(path, self.mode)
            for name, child in self.children:
                child.restore(path / name)
            return
        raise ValueError(f"Unknown snapshot kind: {self.kind}")


def lexists(path: Path) -> bool:
    """Return true for existing paths and dangling symlinks."""
    return path.exists() or path.is_symlink()


def topmost_missing_parent(path: Path) -> Path | None:
    """Return the highest missing parent created when mutating *path*.

    Snapshotting this path as ``absent`` lets rollback remove every directory
    created below the nearest existing parent without snapshotting a whole home
    directory.
    """
    current = Path(path).parent
    missing: list[Path] = []
    while current != current.parent and not lexists(current):
        missing.append(current)
        current = current.parent
    if not missing:
        return None
    return missing[-1]


def transaction_roots(paths: Iterable[Path]) -> list[Path]:
    """Return exact mutation paths, not recursively captured parent sentinels."""
    return list(dict.fromkeys(Path(os.path.abspath(path)) for path in paths))


def _remove_path(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink(missing_ok=True)
        return
    if path.is_dir():
        shutil.rmtree(path)


class FilesystemTransaction:
    """Rollback a bounded set of filesystem roots unless explicitly committed."""

    def __init__(self, paths: Iterable[Path]) -> None:
        self._paths = transaction_roots(paths)
        self._snapshots: list[tuple[Path, PathSnapshot]] = []
        self._missing_parents: set[Path] = set()
        self._moves: dict[Path, Path] = {}
        self._committed = False

    def __enter__(self) -> "FilesystemTransaction":
        for path in self._paths:
            if path == path.parent or (
                path.is_dir() and not path.is_symlink()
                and path.resolve() in {Path.home().resolve(), Path(path.anchor)}
            ):
                raise ValueError(f"Refusing unbounded transaction root: {path}")
            parent = path.parent
            while parent != parent.parent and not lexists(parent):
                self._missing_parents.add(parent)
                parent = parent.parent
        self._snapshots = [(path, PathSnapshot.capture(path)) for path in self._paths]
        return self

    def move_aside(self, source: Path, destination: Path) -> None:
        """Move a captured object to a distinct, unused same-directory backup.

        Rollback renames the original back rather than reconstructing it or
        removing a directory containing unrelated siblings.
        """
        source = Path(os.path.abspath(source))
        destination = Path(os.path.abspath(destination))
        if (source not in self._paths or source in self._moves
                or source.parent != destination.parent or lexists(destination)):
            raise ValueError(f"Invalid transaction backup: {destination}")
        os.rename(source, destination)
        self._moves[source] = destination

    def commit(self) -> None:
        self._committed = True

    def rollback(self) -> None:
        failures: list[str] = []
        for path, snapshot in reversed(self._snapshots):
            try:
                if path in self._moves:
                    backup = self._moves[path]
                    if not lexists(backup):
                        raise OSError(f"Original backup missing: {backup}")
                    _remove_path(path)
                    os.rename(backup, path)
                elif PathSnapshot.capture(path) != snapshot:
                    snapshot.restore(path)
            except (OSError, ValueError) as exc:
                failures.append(f"{path}: {exc}")
        # A parent may now contain files unrelated to this transaction. Never
        # recursively delete it. Empty parents are the only cleanup targets.
        for parent in sorted(self._missing_parents, key=lambda p: len(p.parts), reverse=True):
            try:
                parent.rmdir()
            except FileNotFoundError:
                pass
            except OSError as exc:
                if exc.errno not in {errno.ENOTEMPTY, errno.EEXIST}:
                    failures.append(f"{parent}: {exc}")
        if failures:
            raise OSError("Transaction rollback incomplete: " + "; ".join(failures))

    def __exit__(self, exc_type, exc, tb) -> bool:
        if exc_type is not None or not self._committed:
            self.rollback()
        return False
