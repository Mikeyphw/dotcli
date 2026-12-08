from __future__ import annotations

import errno
import os
import stat
import sys
from collections.abc import Iterable
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path

if sys.version_info >= (3, 11):
    from typing import Self
else:
    from typing import TypeVar

    Self = TypeVar("Self", bound="FilesystemTransaction")

from .filesystem_integrity import (
    BoundDirectory,
    FileMetadata,
    ParentWitness,
    PublicationConflict,
    fingerprint,
    identity,
    open_regular,
    publish_file,
    publish_symlink,
    rename_noreplace,
    sync_directory,
)


@dataclass(frozen=True)
class PathSnapshot:
    kind: str
    mode: int = 0
    data: bytes = b""
    link_target: str = ""
    identity: tuple[int, int] | None = field(default=None, compare=False)
    metadata: FileMetadata | None = None
    links: int = 0

    @classmethod
    def capture(cls, path: Path, *, move_only: bool = False) -> PathSnapshot:
        try:
            info = path.lstat()
        except FileNotFoundError:
            return cls(kind="absent")
        mode = stat.S_IMODE(info.st_mode)
        obj_identity = identity(info)
        if stat.S_ISLNK(info.st_mode):
            target = os.readlink(path)
            meta = FileMetadata.capture(path, info)
            if fingerprint(path.lstat()) != fingerprint(info):
                raise OSError(f"Filesystem object changed during snapshot: {path}")
            return cls(kind="symlink", mode=mode, link_target=target,
                       identity=obj_identity, metadata=meta, links=info.st_nlink)
        if stat.S_ISREG(info.st_mode):
            if info.st_nlink > 1 and not move_only:
                raise ValueError(f"Hard-linked file requires an explicit move: {path}")
            fd = open_regular(path, info)
            with os.fdopen(fd, "rb") as stream:
                meta = FileMetadata.capture(stream.fileno(), info)
                data = stream.read()
                if (fingerprint(os.fstat(stream.fileno())) != fingerprint(info)
                        or fingerprint(path.lstat()) != fingerprint(info)):
                    raise OSError(f"Filesystem object changed during snapshot: {path}")
            return cls(kind="file", mode=mode, data=data, identity=obj_identity,
                       metadata=meta, links=info.st_nlink)
        if stat.S_ISDIR(info.st_mode) and move_only:
            # Preserve directory identity by rename, never inspect descendants.
            return cls(kind="directory-move", mode=mode, identity=obj_identity,
                       metadata=FileMetadata.capture(path, info), links=info.st_nlink)
        raise ValueError(f"Unsupported filesystem object for transaction: {path}")

    def matches_original(self, other: PathSnapshot) -> bool:
        return self == other and self.identity == other.identity

    def restore(self, path: Path, witness: ParentWitness | None = None) -> None:
        witness = witness or ParentWitness.capture(path.parent)
        witness.verify()
        if self.kind == "absent":
            _remove_path(path, witness)
            return
        if self.kind not in {"symlink", "file"} or self.metadata is None:
            raise ValueError(f"Snapshot requires a recorded move: {path}")
        if self.links > 1:
            raise OSError(f"Cannot reconstruct hard-link identity: {path}")
        current = self.capture(path, move_only=True)
        if (self.kind == "file" and current.kind == "file"
                and current.identity == self.identity and current.data == self.data
                and current.links == 1):
            info = path.lstat()
            if identity(info) != self.identity:
                raise PublicationConflict(path)
            fd = open_regular(path, info)
            try:
                self.metadata.apply(fd)
                os.fsync(fd)
            finally:
                os.close(fd)
            witness.verify()
        elif self.kind == "symlink":
            publish_symlink(path, self.link_target, self.metadata, witness)
        else:
            def write(fd: int) -> None:
                with os.fdopen(os.dup(fd), "wb") as stream:
                    stream.write(self.data)
            publish_file(path, write, metadata=self.metadata, restore_times=True,
                         restore=True, witness=witness)
        observed = self.capture(path)
        if observed != self:
            raise OSError(f"Rollback content or metadata readback differs: {path}")


def lexists(path: Path) -> bool:
    """Return true for existing paths and dangling symlinks."""
    try:
        path.lstat()
        return True
    except FileNotFoundError:
        return False


def topmost_missing_parent(path: Path) -> Path | None:
    """Return the highest missing parent created when mutating *path*.

    This is a discovery helper only. Missing directories must be removed
    individually with rmdir, never recursively.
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


def _remove_path(path: Path, witness: ParentWitness) -> None:
    witness.verify()
    if not lexists(path):
        return
    with BoundDirectory(witness) as parent:
        parent.remove(path.name)


_active: ContextVar[tuple[FilesystemTransaction, ...]] = ContextVar(
    "dotcli_active_transactions", default=()
)


def mark_mutation_conflict(path: Path) -> None:
    absolute = Path(os.path.abspath(path))
    for transaction in _active.get():
        if absolute in transaction._snapshots:
            transaction._conflicted.add(absolute)


def verify_mutation_parent(path: Path) -> ParentWitness:
    """Use the pre-mutation witness for a declared leaf in an active scope."""
    absolute = Path(os.path.abspath(path))
    witness = None
    for transaction in _active.get():
        if absolute in transaction._witnesses:
            witness = transaction._witnesses[absolute]
            witness.verify()
    return witness or ParentWitness.capture(absolute.parent)


_collecting: ContextVar[FilesystemTransaction | None] = ContextVar(
    "dotcli_collecting_transaction", default=None
)


class FilesystemTransaction:
    """Rollback declared leaves and explicit backup moves, never a parent tree.

    ``directories`` describes directories that may be created, but existing
    directories are not captured. ``move_only`` allows an explicit directory
    replacement by rename; its contents are never read or reconstructed.
    ``collect_nested`` lets composite callers collect actual subordinate
    transaction paths before those writes occur.
    """

    def __init__(self, paths: Iterable[Path], *, directories: Iterable[Path] = (),
                 move_only: Iterable[Path] = (), collect_nested: bool = False) -> None:
        self._paths = transaction_roots(paths)
        self._directories = transaction_roots(directories)
        self._move_only = set(transaction_roots(move_only))
        self._snapshots: dict[Path, PathSnapshot] = {}
        self._missing_parents: dict[Path, ParentWitness] = {}
        self._witnesses: dict[Path, ParentWitness] = {}
        self._directory_witnesses: dict[Path, ParentWitness] = {}
        self._active_token = None
        self._moves: dict[Path, Path] = {}
        self._committed = False
        self._conflicted: set[Path] = set()
        self._collect_nested = collect_nested
        self._parent: FilesystemTransaction | None = None
        self._token = None

    @staticmethod
    def _guard(path: Path) -> None:
        physical = path.parent.resolve() / path.name
        home = Path.home().resolve()
        if path == path.parent or physical == home or physical in home.parents:
            raise ValueError(f"Refusing unbounded transaction root: {path}")

    def _include(self, paths: Iterable[Path], directories: Iterable[Path],
                 move_only: set[Path]) -> None:
        for path in paths:
            self._guard(path)
            if path in self._snapshots:
                self._witnesses[path].verify()
                continue
            # A directory replacement and a descendant write are ambiguous.
            if any(p in path.parents or path in p.parents for p in self._snapshots):
                raise ValueError(f"Overlapping transaction objects: {path}")
            witness = ParentWitness.capture(path.parent)
            physical = witness.physical_parent / path.name
            for existing, existing_witness in self._witnesses.items():
                other = existing_witness.physical_parent / existing.name
                if physical == other or physical in other.parents or other in physical.parents:
                    raise ValueError(f"Overlapping physical transaction objects: {path}")
            self._snapshots[path] = PathSnapshot.capture(path, move_only=path in move_only)
            witness.verify()
            self._witnesses[path] = witness
            self._record_missing(path.parent)
        for path in directories:
            self._guard(path)
            if lexists(path) and (path.is_symlink() or not path.is_dir()):
                raise ValueError(f"Expected real scaffold directory: {path}")
            self._directory_witnesses.setdefault(path, ParentWitness.capture(path)).verify()
            self._record_missing(path)

    def _record_missing(self, parent: Path) -> None:
        while parent != parent.parent and not lexists(parent):
            self._missing_parents.setdefault(parent, ParentWitness.capture(parent.parent))
            parent = parent.parent

    def __enter__(self) -> Self:
        self._include(self._paths, self._directories, self._move_only)
        self._parent = _collecting.get()
        ancestor = self._parent
        while ancestor is not None:
            ancestor._include(self._paths, self._directories, self._move_only)
            ancestor = ancestor._parent
        if self._collect_nested:
            self._token = _collecting.set(self)
        self._active_token = _active.set((*_active.get(), self))
        return self

    def move_aside(self, source: Path, destination: Path) -> None:
        """Rename a declared object to an unused sibling, preserving its inode."""
        source = Path(os.path.abspath(source))
        destination = Path(os.path.abspath(destination))
        if (source not in self._snapshots or source in self._moves
                or source.parent != destination.parent or lexists(destination)
                or destination in self._snapshots):
            raise ValueError(f"Invalid transaction backup: {destination}")
        ancestor = self._parent
        while ancestor is not None:
            # Ancestors can adopt only an original, not an already changed object.
            if (source in ancestor._moves or destination in ancestor._snapshots
                    or not ancestor._snapshots[source].matches_original(self._snapshots[source])):
                raise ValueError(f"Conflicting nested transaction backup: {source}")
            ancestor = ancestor._parent
        witness = self._witnesses[source]
        witness.verify()
        original = self._snapshots[source]
        if not original.matches_original(PathSnapshot.capture(source, move_only=True)):
            mark_mutation_conflict(source)
            raise ValueError(f"Transaction backup source changed: {source}")
        with BoundDirectory(witness) as parent:
            if parent.stat(destination.name) is not None:
                raise ValueError(f"Transaction backup destination exists: {destination}")
            rename_noreplace(parent.fd, source.name, destination.name)
            self._moves[source] = destination
            if not original.matches_original(PathSnapshot.capture(destination, move_only=True)):
                raise OSError(f"Original backup identity changed: {destination}")
            sync_directory(parent.fd)

    def commit(self) -> None:
        if self._conflicted:
            raise OSError("Transaction has conflicting external mutations")
        for witness in (*self._witnesses.values(), *self._directory_witnesses.values()):
            witness.verify()
        for original, backup in self._moves.items():
            if not self._snapshots[original].matches_original(PathSnapshot.capture(backup, move_only=True)):
                raise OSError(f"Original backup changed before commit: {backup}")
        self._committed = True

    def rollback(self) -> None:
        failures: list[str] = []
        for path, snapshot in reversed(list(self._snapshots.items())):
            try:
                witness = self._witnesses[path]
                witness.verify()
                if path in self._conflicted:
                    raise OSError(f"External publication conflict; preserving current object: {path}")
                if path in self._moves:
                    backup = self._moves[path]
                    if not lexists(backup):
                        raise OSError(f"Original backup missing: {backup}")
                    if not snapshot.matches_original(PathSnapshot.capture(backup, move_only=True)):
                        raise OSError(f"Original backup changed: {backup}")
                    with BoundDirectory(witness) as parent:
                        parent.remove(path.name)
                        parent.verify()
                        rename_noreplace(parent.fd, backup.name, path.name)
                        sync_directory(parent.fd)
                    if not snapshot.matches_original(PathSnapshot.capture(path, move_only=True)):
                        raise OSError(f"Restored backup readback differs: {path}")
                elif PathSnapshot.capture(path, move_only=True) != snapshot:
                    if snapshot.kind == "directory-move":
                        raise OSError(f"Directory changed without a recorded backup: {path}")
                    snapshot.restore(path, witness)
            except (OSError, ValueError) as exc:
                failures.append(f"{path}: {exc}")
        for parent in sorted(self._missing_parents, key=lambda p: len(p.parts), reverse=True):
            try:
                witness = self._missing_parents[parent]
                witness.verify()
                if lexists(parent):
                    with BoundDirectory(witness) as bound:
                        info = bound.stat(parent.name)
                        if info is not None:
                            if not stat.S_ISDIR(info.st_mode):
                                raise OSError(f"Unexpected scaffold object: {parent}")
                            # A nested rollback can remove its own scaffold.
                            # Reconcile only that exact, observed inode with
                            # the enclosing transactions; a reappearing path
                            # remains a conflict, not a new trusted parent.
                            bound.remove(parent.name)
                            for active in _active.get():
                                for observed in (*active._witnesses.values(),
                                                 *active._directory_witnesses.values(),
                                                 *active._missing_parents.values()):
                                    if observed.observed.get(parent) == identity(info):
                                        observed.removed.add(parent)
            except FileNotFoundError:
                pass
            except OSError as exc:
                if exc.errno not in {errno.ENOTEMPTY, errno.EEXIST}:
                    failures.append(f"{parent}: {exc}")
        if failures:
            raise OSError("Transaction rollback incomplete: " + "; ".join(failures))

    def __exit__(self, exc_type, exc, tb) -> bool:
        try:
            if isinstance(exc, PublicationConflict):
                mark_mutation_conflict(exc.path)
            if exc_type is not None or not self._committed:
                self.rollback()
            elif self._parent is not None:
                self._parent._moves.update(self._moves)
        finally:
            if self._active_token is not None:
                _active.reset(self._active_token)
            if self._token is not None:
                _collecting.reset(self._token)
        return False
