"""Filesystem integrity primitives for exact-leaf mutation transactions.

A stable directory descriptor confines publication to the selected parent.
DotCLI mutation scopes reserve resources before publishing through these primitives.
"""

from __future__ import annotations

import ctypes
import errno
import os
import secrets
import stat
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

if sys.version_info >= (3, 11):
    from typing import Self
else:
    from typing import TypeVar

    Self = TypeVar("Self", bound="BoundDirectory")

_UNSUPPORTED = {errno.ENOSYS, errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP}


def identity(info: os.stat_result) -> tuple[int, int]:
    return info.st_dev, info.st_ino


def fingerprint(info: os.stat_result) -> tuple[int, ...]:
    return (
        *identity(info),
        info.st_mode,
        info.st_uid,
        info.st_gid,
        info.st_nlink,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
    )


def lstat_or_none(path: Path) -> os.stat_result | None:
    try:
        return path.lstat()
    except FileNotFoundError:
        return None


@dataclass(frozen=True)
class ParentWitness:
    """Remember the existing anchor, even when a leaf's parent is not created yet."""

    parent: Path
    anchor: Path
    physical: Path
    anchor_identity: tuple[int, int]
    observed: dict[Path, tuple[int, int]] = field(
        default_factory=dict, compare=False, repr=False
    )
    removed: set[Path] = field(default_factory=set, compare=False, repr=False)

    @classmethod
    def capture(cls, parent: Path) -> ParentWitness:
        parent = Path(os.path.abspath(parent))
        anchor = parent
        while lstat_or_none(anchor) is None and anchor != anchor.parent:
            anchor = anchor.parent
        physical = anchor.resolve(strict=True)
        info = physical.stat()
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError(f"Expected directory ancestor: {anchor}")
        return cls(parent, anchor, physical, identity(info))

    @property
    def physical_parent(self) -> Path:
        return self.physical / self.parent.relative_to(self.anchor)

    def verify(self) -> None:
        try:
            if (
                self.anchor.resolve(strict=True) != self.physical
                or identity(self.physical.stat()) != self.anchor_identity
            ):
                raise OSError(f"Filesystem parent identity changed: {self.anchor}")
        except (FileNotFoundError, RuntimeError) as exc:
            raise OSError(f"Filesystem parent identity changed: {self.anchor}") from exc
        current = self.anchor
        for part in self.parent.relative_to(self.anchor).parts:
            current = current / part
            info = lstat_or_none(current)
            if info is None:
                if current in self.observed and current not in self.removed:
                    raise OSError(f"Filesystem parent disappeared: {current}")
                break
            if current in self.removed:
                raise OSError(f"Removed filesystem parent reappeared: {current}")
            if not stat.S_ISDIR(info.st_mode):
                raise OSError(f"Unexpected filesystem parent: {current}")
            if self.observed.setdefault(current, identity(info)) != identity(info):
                raise OSError(f"Filesystem parent identity changed: {current}")
        if self.parent.resolve() != self.physical_parent:
            raise OSError(f"Filesystem parent resolution changed: {self.parent}")


def _xattrs(target: int | Path) -> tuple[tuple[str, bytes], ...] | None:
    """None means unavailable, not an empty set of extended attributes."""
    if not all(
        hasattr(os, name)
        for name in ("listxattr", "getxattr", "setxattr", "removexattr")
    ):
        return None
    kwargs = {} if isinstance(target, int) else {"follow_symlinks": False}
    try:
        names = os.listxattr(target, **kwargs)
    except OSError as exc:
        if exc.errno in _UNSUPPORTED:
            return None
        raise
    return tuple((name, os.getxattr(target, name, **kwargs)) for name in sorted(names))


@dataclass(frozen=True)
class FileMetadata:
    mode: int
    uid: int
    gid: int
    # Reading a file/link may change atime, which is restored but not used as
    # a change detector. ctime cannot be set and is only a race witness.
    atime_ns: int = field(compare=False)
    mtime_ns: int
    xattrs: tuple[tuple[str, bytes], ...] | None

    @classmethod
    def capture(cls, target: int | Path, info: os.stat_result) -> FileMetadata:
        return cls(
            stat.S_IMODE(info.st_mode),
            info.st_uid,
            info.st_gid,
            info.st_atime_ns,
            info.st_mtime_ns,
            _xattrs(target),
        )

    def apply(
        self,
        target: int | Path,
        *,
        mode: int | None = None,
        times: bool = True,
        symlink: bool = False,
    ) -> None:
        info = os.fstat(target) if isinstance(target, int) else target.lstat()
        desired_mode = self.mode if mode is None else mode
        if (info.st_uid, info.st_gid) != (self.uid, self.gid):
            if isinstance(target, int):
                os.fchown(target, self.uid, self.gid)
            else:
                os.chown(target, self.uid, self.gid, follow_symlinks=False)
        if not symlink:
            if isinstance(target, int):
                os.fchmod(target, desired_mode)
            else:
                os.chmod(target, desired_mode, follow_symlinks=False)
        if self.xattrs is not None:
            current = _xattrs(target)
            if current is None:
                raise OSError("Extended attributes unavailable on restore destination")
            existing, desired = dict(current), dict(self.xattrs)
            kwargs = {} if isinstance(target, int) else {"follow_symlinks": False}
            for name in existing.keys() - desired.keys():
                os.removexattr(target, name, **kwargs)
            for name, value in desired.items():
                if existing.get(name) != value:
                    os.setxattr(target, name, value, **kwargs)
        if times:
            kwargs = {} if isinstance(target, int) else {"follow_symlinks": False}
            os.utime(target, ns=(self.atime_ns, self.mtime_ns), **kwargs)
        info = os.fstat(target) if isinstance(target, int) else target.lstat()
        observed = FileMetadata.capture(target, info)
        if (
            observed.mode != desired_mode
            or observed.uid != self.uid
            or observed.gid != self.gid
            or (self.xattrs is not None and observed.xattrs != self.xattrs)
            or (
                times
                and (
                    observed.atime_ns != self.atime_ns
                    or observed.mtime_ns != self.mtime_ns
                )
            )
        ):
            raise OSError(
                "Filesystem metadata readback differs from requested metadata"
            )


def open_regular(path: Path, expected: os.stat_result) -> int:
    """Do not open a replaced symlink, FIFO, or other unexpected object."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    noatime = getattr(os, "O_NOATIME", 0)
    try:
        fd = os.open(path, flags | noatime)
    except OSError as exc:
        if not noatime or exc.errno not in _UNSUPPORTED | {errno.EPERM, errno.EACCES}:
            raise
        fd = os.open(path, flags)
    try:
        actual = os.fstat(fd)
        if not stat.S_ISREG(actual.st_mode) or fingerprint(actual) != fingerprint(
            expected
        ):
            raise OSError(f"Filesystem object changed before open: {path}")
        return fd
    except BaseException:
        os.close(fd)
        raise


def sync_directory(fd: int) -> None:
    try:
        os.fsync(fd)
    except OSError as exc:
        # Some Android/shared filesystems cannot fsync directories. Never
        # hide actual IO or permission errors as a capability limitation.
        if exc.errno not in _UNSUPPORTED:
            raise


def rename_noreplace(
    fd: int, source: str, destination: str, *, dst_fd: int | None = None
) -> None:
    """Native no-clobber rename; optional hard-link fallback for leaves only."""
    dst_fd = fd if dst_fd is None else dst_fd
    libc = ctypes.CDLL(None, use_errno=True)
    rename = getattr(libc, "renameat2", None)
    if rename is not None:
        rename.argtypes = [
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_uint,
        ]
        rename.restype = ctypes.c_int
        if rename(fd, os.fsencode(source), dst_fd, os.fsencode(destination), 1) == 0:
            return
        code = ctypes.get_errno()
        if code not in _UNSUPPORTED:
            raise OSError(code, os.strerror(code), destination)
    info = os.stat(source, dir_fd=fd, follow_symlinks=False)
    if stat.S_ISDIR(info.st_mode):
        raise OSError(
            errno.ENOTSUP, "Atomic no-clobber directory rename unavailable", destination
        )
    # link() atomically refuses an existing destination. Do not silently fall
    # back to a clobbering rename on a platform without either capability.
    from .asset_transactions import fallback_begin, fallback_end

    records = fallback_begin()
    try:
        os.link(
            source, destination, src_dir_fd=fd, dst_dir_fd=dst_fd, follow_symlinks=False
        )
    except (NotImplementedError, AttributeError) as exc:
        fallback_end(records, failed_link=True)
        raise OSError(
            errno.ENOTSUP, "Atomic no-clobber publication unavailable", destination
        ) from exc
    except OSError:
        # The link syscall reported failure, so it made no new name. If a
        # concurrent outsider created the destination, do not erase it.
        fallback_end(records, failed_link=True)
        raise
    linked = None
    try:
        linked = os.stat(destination, dir_fd=dst_fd, follow_symlinks=False)
        if identity(linked) != identity(info):
            raise OSError("No-clobber hard-link identity differs")
        os.unlink(source, dir_fd=fd)
    except BaseException:
        # The original name has not been unlinked successfully. Remove only
        # the additional name created by this fallback, if still ours.
        try:
            current = os.stat(destination, dir_fd=dst_fd, follow_symlinks=False)
            if linked is not None and identity(current) == identity(linked):
                os.unlink(destination, dir_fd=dst_fd)
        except FileNotFoundError:
            pass
        sync_directory(dst_fd)
        if fd != dst_fd:
            sync_directory(fd)
        fallback_end(records)
        raise
    # Both containing directories must be durable before forgetting the
    # two-name interval. Recovery can safely resume if this sync fails.
    sync_directory(dst_fd)
    if fd != dst_fd:
        sync_directory(fd)
    fallback_end(records)


class PublicationConflict(FileExistsError):
    """A competing leaf must not be erased by transaction rollback."""

    def __init__(self, path: Path):
        self.path = path
        super().__init__(errno.EEXIST, "Publication destination changed", str(path))


class BoundDirectory:
    """Use dirfd-relative operations on POSIX, fail closed if unavailable."""

    def __init__(self, witness: ParentWitness):
        self.witness = witness
        self.fd: int | None = None

    def __enter__(self) -> Self:
        self.witness.verify()
        if not hasattr(os, "O_DIRECTORY") or os.open not in os.supports_dir_fd:
            raise OSError(errno.ENOTSUP, "Directory-relative publication unavailable")
        self.fd = os.open(
            self.witness.physical_parent,
            os.O_RDONLY | os.O_DIRECTORY | getattr(os, "O_NOFOLLOW", 0),
        )
        try:
            self.verify()
            return self
        except BaseException:
            os.close(self.fd)
            self.fd = None
            raise

    def verify(self) -> None:
        assert self.fd is not None
        self.witness.verify()
        if identity(os.fstat(self.fd)) != identity(self.witness.parent.stat()):
            raise OSError(f"Publication parent changed: {self.witness.parent}")

    def stat(self, name: str) -> os.stat_result | None:
        try:
            return os.stat(name, dir_fd=self.fd, follow_symlinks=False)
        except FileNotFoundError:
            return None

    def replace(
        self, temporary: str, name: str, expected: os.stat_result | None
    ) -> None:
        self.verify()
        current = self.stat(name)
        if (current is None) != (expected is None) or (
            current is not None
            and expected is not None
            and fingerprint(current) != fingerprint(expected)
        ):
            raise PublicationConflict(self.witness.parent / name)
        staged = self.stat(temporary)
        if staged is None:
            raise OSError("Publication candidate missing")
        from .asset_transactions import (
            _journals_for,
            mutation_finish,
            mutation_intent,
            rename_context,
        )
        from .transaction_journal import path_state

        destination = self.witness.parent / name
        if _journals_for([destination]):
            mutation_intent({destination: path_state(self.witness.parent / temporary)})
        self.verify()
        current, candidate = self.stat(name), self.stat(temporary)
        if (current is None) != (expected is None) or (
            current is not None
            and expected is not None
            and fingerprint(current) != fingerprint(expected)
        ):
            raise PublicationConflict(destination)
        if candidate is None or fingerprint(candidate) != fingerprint(staged):
            raise OSError("Publication candidate changed before activation")
        if expected is None:
            try:
                with rename_context(self.witness.parent / temporary, destination):
                    rename_noreplace(self.fd, temporary, name)
            except FileExistsError as exc:
                raise PublicationConflict(self.witness.parent / name) from exc
        else:
            os.replace(temporary, name, src_dir_fd=self.fd, dst_dir_fd=self.fd)
        published = self.stat(name)
        if published is None or identity(published) != identity(staged):
            raise OSError("Published filesystem identity differs from candidate")
        self.verify()
        sync_directory(self.fd)
        mutation_finish([destination])

    def create_symlink(self, name: str, source: Path) -> None:
        from .asset_transactions import (
            mark_mutation_conflict,
            stage_creation_failed,
            stage_finished,
            stage_intent,
        )

        target = self.witness.parent / name
        temporary_name = f".{name}.{secrets.token_hex(12)}.tmp"
        temporary = self.witness.parent / temporary_name
        self.verify()
        if self.stat(name) is not None:
            raise PublicationConflict(target)
        try:
            stage_intent(target, temporary)
            anchored = Path(f"/proc/self/fd/{self.fd}")
            if anchored.is_dir():
                (anchored / temporary_name).symlink_to(source)
            else:
                os.symlink(source, temporary_name, dir_fd=self.fd)
        except BaseException:
            stage_creation_failed(target, temporary, self)
            raise
        created = self.stat(temporary_name)
        if created is None:
            stage_creation_failed(target, temporary, self)
            raise OSError("Symlink candidate missing")
        try:
            stage_intent(target, temporary, identity(created))
            self.replace(temporary_name, name, None)
        except PublicationConflict:
            mark_mutation_conflict(target)
            raise
        finally:
            current = self.stat(temporary_name)
            if current is not None and identity(current) == identity(created):
                os.unlink(temporary_name, dir_fd=self.fd)
            stage_finished(target, temporary)

    def remove(self, name: str) -> None:
        self.verify()
        current = self.stat(name)
        if current is None:
            return
        from .asset_transactions import _absent_state, mutation_finish, mutation_intent

        destination = self.witness.parent / name
        mutation_intent({destination: _absent_state()})
        self.verify()
        verified = self.stat(name)
        if verified is None or fingerprint(verified) != fingerprint(current):
            raise PublicationConflict(destination)
        if stat.S_ISDIR(current.st_mode):
            os.rmdir(name, dir_fd=self.fd)
        elif stat.S_ISREG(current.st_mode) or stat.S_ISLNK(current.st_mode):
            os.unlink(name, dir_fd=self.fd)
        else:
            raise ValueError(
                f"Unexpected filesystem object: {self.witness.parent / name}"
            )
        sync_directory(self.fd)
        if self.stat(name) is not None:
            raise PublicationConflict(destination)
        mutation_finish([destination])

    def __exit__(self, *args: object) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


def publish_file(
    path: Path,
    writer: Callable[[int], None],
    *,
    mode: int | None = None,
    metadata: FileMetadata | None = None,
    restore_times: bool = False,
    restore: bool = False,
    witness: ParentWitness | None = None,
    create_only: bool = False,
    new_mode: int | None = None,
    add_execute: bool = False,
) -> None:
    """Stage data and metadata privately, fsync, then atomically replace a leaf."""
    from .asset_transactions import mutation_scope

    info = lstat_or_none(path)
    if info is not None and stat.S_ISREG(info.st_mode) and info.st_nlink > 1:
        raise ValueError(f"Refusing to split hard-linked file: {path}")
    with mutation_scope([path]):
        _publish_file(
            path,
            writer,
            mode=mode,
            metadata=metadata,
            restore_times=restore_times,
            restore=restore,
            witness=witness,
            create_only=create_only,
            new_mode=new_mode,
            add_execute=add_execute,
        )


def _publish_file(
    path: Path,
    writer: Callable[[int], None],
    *,
    mode: int | None = None,
    metadata: FileMetadata | None = None,
    restore_times: bool = False,
    restore: bool = False,
    witness: ParentWitness | None = None,
    create_only: bool = False,
    new_mode: int | None = None,
    add_execute: bool = False,
) -> None:
    path = Path(os.path.abspath(path))
    witness = witness or ParentWitness.capture(path.parent)
    witness.verify()
    from .asset_transactions import (
        ensure_transaction_directory,
        stage_creation_failed,
        stage_finished,
        stage_intent,
    )

    ensure_transaction_directory(path.parent)
    with BoundDirectory(witness) as parent:
        previous = parent.stat(path.name)
        if previous is not None:
            if create_only:
                raise PublicationConflict(path)
            regular = stat.S_ISREG(previous.st_mode)
            if not regular and not (restore and stat.S_ISLNK(previous.st_mode)):
                raise ValueError(
                    f"Refusing non-regular publication destination: {path}"
                )
            if regular and previous.st_nlink > 1:
                raise ValueError(f"Refusing to split hard-linked file: {path}")
            if regular and metadata is None and not restore:
                fd = open_regular(path, previous)
                try:
                    metadata = FileMetadata.capture(fd, previous)
                    if fingerprint(os.fstat(fd)) != fingerprint(previous):
                        raise PublicationConflict(path)
                finally:
                    os.close(fd)
        name = f".{path.name}.{secrets.token_hex(12)}.tmp"
        temporary = path.parent / name
        try:
            stage_intent(path, temporary)
            fd = os.open(
                name,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
                0o600 if new_mode is None else new_mode,
                dir_fd=parent.fd,
            )
        except BaseException:
            stage_creation_failed(path, temporary, parent)
            raise
        try:
            # Derive the former umask-sensitive create mode without mutating
            # process-global umask. The staged file contains no data until
            # its permissions have been reduced to owner-only.
            stage_intent(path, temporary, identity(os.fstat(fd)))
            effective_mode = stat.S_IMODE(os.fstat(fd).st_mode)
            os.fchmod(fd, 0o600)
            writer(fd)
            if metadata is not None:
                metadata.apply(fd, mode=mode, times=restore_times)
            else:
                os.fchmod(fd, effective_mode if mode is None else mode)
            if add_execute:
                os.fchmod(fd, stat.S_IMODE(os.fstat(fd).st_mode) | 0o111)
            os.fsync(fd)
            candidate = parent.stat(name)
            if candidate is None or identity(candidate) != identity(os.fstat(fd)):
                raise OSError("Publication temporary identity changed")
            parent.replace(name, path.name, previous)
        finally:
            try:
                candidate = parent.stat(name)
                if candidate is not None and identity(candidate) == identity(
                    os.fstat(fd)
                ):
                    os.unlink(name, dir_fd=parent.fd)
            finally:
                os.close(fd)
                stage_finished(path, temporary)


def publish_symlink(
    path: Path,
    target: str,
    metadata: FileMetadata,
    witness: ParentWitness,
    *,
    create_only: bool = False,
) -> None:
    from .asset_transactions import mutation_scope

    with mutation_scope([path]):
        _publish_symlink(path, target, metadata, witness, create_only=create_only)


def _publish_symlink(
    path: Path,
    target: str,
    metadata: FileMetadata,
    witness: ParentWitness,
    *,
    create_only: bool = False,
) -> None:
    witness.verify()
    from .asset_transactions import (
        ensure_transaction_directory,
        stage_creation_failed,
        stage_finished,
        stage_intent,
    )

    ensure_transaction_directory(path.parent)
    with BoundDirectory(witness) as parent:
        previous = parent.stat(path.name)
        if previous is not None and create_only:
            raise PublicationConflict(path)
        if previous is not None and (
            not (stat.S_ISREG(previous.st_mode) or stat.S_ISLNK(previous.st_mode))
            or (stat.S_ISREG(previous.st_mode) and previous.st_nlink > 1)
        ):
            raise ValueError(f"Refusing unexpected rollback destination: {path}")
        name = f".{path.name}.{secrets.token_hex(12)}.tmp"
        temporary = path.parent / name
        try:
            stage_intent(path, temporary)
            os.symlink(target, name, dir_fd=parent.fd)
        except BaseException:
            stage_creation_failed(path, temporary, parent)
            raise
        created = parent.stat(name)
        if created is None:
            stage_creation_failed(path, temporary, parent)
            raise OSError("Symlink candidate missing")
        try:
            stage_intent(path, temporary, identity(created))
            # Symlink metadata APIs have no dir_fd for xattrs. On Linux and
            # Android, /proc/self/fd binds the pathname to the open directory.
            anchored = Path(f"/proc/self/fd/{parent.fd}") / name
            if not anchored.is_symlink():
                parent.verify()
                anchored = witness.physical_parent / name
            if created is None or identity(anchored.lstat()) != identity(created):
                raise OSError("Symlink candidate identity changed")
            metadata.apply(anchored, symlink=True)
            parent.verify()
            parent.replace(name, path.name, previous)
        finally:
            current = parent.stat(name)
            if (
                created is not None
                and current is not None
                and identity(current) == identity(created)
            ):
                os.unlink(name, dir_fd=parent.fd)
            stage_finished(path, temporary)
