from __future__ import annotations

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
            path.write_bytes(self.data)
            os.chmod(path, self.mode)
            return
        if self.kind == "directory":
            path.mkdir(parents=True, exist_ok=True)
            os.chmod(path, self.mode)
            for name, child in self.children:
                child.restore(path / name)
            return
        raise ValueError(f"Unknown snapshot kind: {self.kind}")


def _remove_path(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink(missing_ok=True)
        return
    if path.is_dir():
        shutil.rmtree(path)


class FilesystemTransaction:
    """Rollback a bounded set of filesystem roots unless explicitly committed."""

    def __init__(self, paths: Iterable[Path]) -> None:
        unique: list[Path] = []
        seen: set[str] = set()
        for raw_path in paths:
            path = Path(raw_path)
            key = str(path.absolute())
            if key in seen:
                continue
            seen.add(key)
            unique.append(path)
        self._paths = unique
        self._snapshots: list[tuple[Path, PathSnapshot]] = []
        self._committed = False

    def __enter__(self) -> "FilesystemTransaction":
        self._snapshots = [
            (path, PathSnapshot.capture(path)) for path in self._paths
        ]
        return self

    def commit(self) -> None:
        self._committed = True

    def rollback(self) -> None:
        for path, snapshot in reversed(self._snapshots):
            snapshot.restore(path)

    def __exit__(self, exc_type, exc, tb) -> bool:
        if exc_type is not None or not self._committed:
            self.rollback()
        return False
