from __future__ import annotations

import errno
import os
import stat
import sys
import uuid
from collections.abc import Callable, Iterable
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from pathlib import Path

from dotcli.runtime_context import runtime_home

if sys.version_info >= (3, 11):
    from typing import Self
else:
    from typing import TypeVar

    Self = TypeVar("Self", bound="FilesystemTransaction")

from .cancellation import checkpoint, cleanup_scope, defer_signals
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
from .transaction_journal import (
    TransactionJournal,
    path_state,
    snapshot_record,
    witness_from_record,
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
            return cls(
                kind="symlink",
                mode=mode,
                link_target=target,
                identity=obj_identity,
                metadata=meta,
                links=info.st_nlink,
            )
        if stat.S_ISREG(info.st_mode):
            if info.st_nlink > 1 and not move_only:
                raise ValueError(f"Hard-linked file requires an explicit move: {path}")
            fd = open_regular(path, info)
            with os.fdopen(fd, "rb") as stream:
                meta = FileMetadata.capture(stream.fileno(), info)
                data = stream.read()
                if fingerprint(os.fstat(stream.fileno())) != fingerprint(
                    info
                ) or fingerprint(path.lstat()) != fingerprint(info):
                    raise OSError(f"Filesystem object changed during snapshot: {path}")
            return cls(
                kind="file",
                mode=mode,
                data=data,
                identity=obj_identity,
                metadata=meta,
                links=info.st_nlink,
            )
        if stat.S_ISDIR(info.st_mode) and move_only:
            # Preserve directory identity by rename, never inspect descendants.
            return cls(
                kind="directory-move",
                mode=mode,
                identity=obj_identity,
                metadata=FileMetadata.capture(path, info),
                links=info.st_nlink,
            )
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
        if (
            self.kind == "file"
            and current.kind == "file"
            and current.identity == self.identity
            and current.data == self.data
            and current.links == 1
        ):
            info = path.lstat()
            if identity(info) != self.identity:
                raise PublicationConflict(path)
            fd = open_regular(path, info)
            try:
                mutation_intent({path: snapshot_record(self)})
                self.metadata.apply(fd)
                os.fsync(fd)
                mutation_finish([path])
            finally:
                os.close(fd)
            witness.verify()
        elif self.kind == "symlink":
            publish_symlink(path, self.link_target, self.metadata, witness)
        else:

            def write(fd: int) -> None:
                with os.fdopen(os.dup(fd), "wb") as stream:
                    stream.write(self.data)

            publish_file(
                path,
                write,
                metadata=self.metadata,
                restore_times=True,
                restore=True,
                witness=witness,
            )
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


def _active_transactions() -> tuple[FilesystemTransaction, ...]:
    return tuple(
        tx for tx in _active.get() if tx._journal is not None and tx._journal.is_owner()
    )


def mark_mutation_conflict(path: Path) -> None:
    absolute = Path(os.path.abspath(path))
    for transaction in _active_transactions():
        if absolute in transaction._snapshots:
            transaction._conflicted.add(absolute)
            if (
                transaction._journal is not None
                and str(absolute) not in transaction._journal.state["conflicts"]
            ):
                transaction._journal.state["conflicts"].append(str(absolute))
                transaction._journal.save()


def verify_mutation_parent(path: Path) -> ParentWitness:
    """Use the pre-mutation witness for a declared leaf in an active scope."""
    absolute = Path(os.path.abspath(path))
    witness = None
    for transaction in _active_transactions():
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

    def __init__(
        self,
        paths: Iterable[Path],
        *,
        directories: Iterable[Path] = (),
        move_only: Iterable[Path] = (),
        collect_nested: bool = False,
        restrict_nested: bool = False,
        verify_preimages: Callable[[dict[Path, PathSnapshot]], None] | None = None,
    ) -> None:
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
        self._restrict_nested = restrict_nested
        if restrict_nested and not collect_nested:
            raise ValueError(
                "Restricted transactions must collect nested native writes"
            )
        self._verify_preimages = verify_preimages
        self._parent: FilesystemTransaction | None = None
        self._token = None
        self._journal: TransactionJournal | None = None
        self._owns_journal = False
        self._rolling_back = False
        self._signal_guard = None

    @staticmethod
    def _guard(path: Path) -> None:
        physical = path.parent.resolve() / path.name
        protected_homes = {runtime_home().resolve(), Path.home().resolve()}
        if path == path.parent or any(
            physical == home or physical in home.parents for home in protected_homes
        ):
            raise ValueError(f"Refusing unbounded transaction root: {path}")

    def _stable_witness(self, parent: Path) -> ParentWitness:
        # A later nested stage may be anchored inside a directory created by
        # an earlier stage of this same journal. Anchor to the original
        # pre-transaction ancestor so a verified rollback of that scaffold
        # does not make the outer rollback appear to be external substitution.
        owner = self
        while owner is not None:
            candidates = [
                path
                for path in owner._missing_parents
                if path == parent or path in parent.parents
            ]
            if candidates:
                base = owner._missing_parents[
                    min(candidates, key=lambda p: len(p.parts))
                ]
                base.verify()
                witness = replace(
                    base,
                    parent=parent,
                    observed=dict(base.observed),
                    removed=set(base.removed),
                )
                witness.verify()
                return witness
            owner = owner._parent
        return ParentWitness.capture(parent)

    def _include(
        self,
        paths: Iterable[Path],
        directories: Iterable[Path],
        move_only: set[Path],
        *,
        witnessed: dict[Path, PathSnapshot] | None = None,
    ) -> None:
        for path in paths:
            self._guard(path)
            if path in self._snapshots:
                self._witnesses[path].verify()
                continue
            # A directory replacement and a descendant write are ambiguous.
            if any(p in path.parents or path in p.parents for p in self._snapshots):
                raise ValueError(f"Overlapping transaction objects: {path}")
            witness = self._stable_witness(path.parent)
            physical = witness.physical_parent / path.name
            for existing, existing_witness in self._witnesses.items():
                other = existing_witness.physical_parent / existing.name
                if (
                    physical == other
                    or physical in other.parents
                    or other in physical.parents
                ):
                    raise ValueError(
                        f"Overlapping physical transaction objects: {path}"
                    )
            self._snapshots[path] = (
                witnessed[path]
                if witnessed is not None and path in witnessed
                else PathSnapshot.capture(path, move_only=path in move_only)
            )
            witness.verify()
            self._witnesses[path] = witness
            self._record_missing(path.parent)
        for path in directories:
            self._guard(path)
            if lexists(path) and (path.is_symlink() or not path.is_dir()):
                raise ValueError(f"Expected real scaffold directory: {path}")
            self._directory_witnesses.setdefault(
                path, self._stable_witness(path)
            ).verify()
            self._record_missing(path)

    def _record_missing(self, parent: Path) -> None:
        while parent != parent.parent and not lexists(parent):
            self._missing_parents.setdefault(
                parent, self._stable_witness(parent.parent)
            )
            parent = parent.parent

    def __enter__(self) -> Self:
        checkpoint()
        self._signal_guard = defer_signals()
        self._signal_guard.__enter__()
        try:
            return self._enter_protected()
        except BaseException:
            self._signal_guard.__exit__(*sys.exc_info())
            raise

    def _enter_protected(self) -> Self:
        self._parent = _collecting.get()
        if self._parent is not None and self._parent not in _active_transactions():
            self._parent = None
        ancestor = self._parent
        while ancestor is not None:
            if ancestor._restrict_nested:
                if any(path not in ancestor._snapshots for path in self._paths):
                    raise ValueError(
                        "Nested publication exceeds reviewed transaction scope"
                    )
                if any(
                    path not in ancestor._directory_witnesses
                    and not any(
                        path in target.parents for target in ancestor._snapshots
                    )
                    for path in self._directories
                ):
                    raise ValueError(
                        "Nested directory exceeds reviewed transaction scope"
                    )
            ancestor = ancestor._parent
        if self._parent is None:
            self._journal = TransactionJournal.create()
            self._owns_journal = True
        else:
            self._journal = self._parent._journal
        assert self._journal is not None
        try:
            # Acquire durable scope before taking any filesystem preimages.
            for path in (*self._paths, *self._directories):
                self._guard(path)
            self._journal.reserve([*self._paths, *self._directories])
            from .config_revisions import verify_observed

            verify_observed(self._paths)
            self._include(self._paths, self._directories, self._move_only)
            # A caller may bind an independently observed, read-only plan to
            # the exact preimages captured under native resource reservation.
            # Refuse before registering backups or performing any mutation.
            if self._verify_preimages is not None:
                self._verify_preimages(dict(self._snapshots))
            ancestor = self._parent
            while ancestor is not None:
                ancestor._include(
                    self._paths,
                    self._directories,
                    self._move_only,
                    witnessed=(
                        self._snapshots if self._verify_preimages is not None else None
                    ),
                )
                self._journal.add(ancestor)
                ancestor = ancestor._parent
            self._journal.add(self)
            if self._verify_preimages is not None:
                for path in self._snapshots:
                    self._journal.state["entries"][str(path)]["strict_preimage"] = True
                self._journal.save()
        except BaseException:
            if self._owns_journal:
                self._journal.close("rolled-back")
            raise
        if self._collect_nested:
            self._token = _collecting.set(self)
        self._active_token = _active.set((*_active_transactions(), self))
        return self

    def move_aside(self, source: Path, destination: Path) -> None:
        """Rename a declared object to an unused sibling, preserving its inode."""
        source = Path(os.path.abspath(source))
        destination = Path(os.path.abspath(destination))
        if (
            source not in self._snapshots
            or source in self._moves
            or source.parent != destination.parent
            or lexists(destination)
            or destination in self._snapshots
        ):
            raise ValueError(f"Invalid transaction backup: {destination}")
        ancestor = self._parent
        while ancestor is not None:
            # Ancestors can adopt only an original, not an already changed object.
            if (
                source in ancestor._moves
                or destination in ancestor._snapshots
                or not ancestor._snapshots[source].matches_original(
                    self._snapshots[source]
                )
            ):
                raise ValueError(f"Conflicting nested transaction backup: {source}")
            ancestor = ancestor._parent
        if self._journal is not None:
            self._journal.reserve([destination])
        witness = self._witnesses[source]
        witness.verify()
        original = self._snapshots[source]
        if not original.matches_original(PathSnapshot.capture(source, move_only=True)):
            mark_mutation_conflict(source)
            raise ValueError(f"Transaction backup source changed: {source}")
        with BoundDirectory(witness) as parent:
            if parent.stat(destination.name) is not None:
                raise ValueError(
                    f"Transaction backup destination exists: {destination}"
                )
            if self._journal is not None:
                self._journal.state["moves"][str(source)] = str(destination)
                self._journal.save()
            mutation_intent({source: _absent_state()})
            with rename_context(source, destination):
                rename_noreplace(parent.fd, source.name, destination.name)
            self._moves[source] = destination
            if not original.matches_original(
                PathSnapshot.capture(destination, move_only=True)
            ):
                raise OSError(f"Original backup identity changed: {destination}")
            sync_directory(parent.fd)
            mutation_finish([source])

    @property
    def identifier(self) -> str | None:
        return self._journal.state["id"] if self._journal is not None else None

    def commit(self, *, deployment_verification: dict | None = None) -> None:
        checkpoint()
        if self._journal is not None:
            self._journal._assert_owner()
        if self._conflicted:
            raise OSError("Transaction has conflicting external mutations")
        for witness in (*self._witnesses.values(), *self._directory_witnesses.values()):
            witness.verify()
        for original, backup in self._moves.items():
            if not self._snapshots[original].matches_original(
                PathSnapshot.capture(backup, move_only=True)
            ):
                raise OSError(f"Original backup changed before commit: {backup}")
        for path in self._snapshots:
            self._verify_managed_precondition(path)
        if deployment_verification is not None:
            from .execution_coordinator import current_execution_identifier
            from .transaction_journal import deployment_verification_reference

            if (
                not self._owns_journal
                or self._journal is None
                or current_execution_identifier() is None
                or self._journal.state.get("execution_id")
                != current_execution_identifier()
            ):
                raise ValueError(
                    "Deployment verification requires the owning native transaction"
                )
            self._journal.pending_deployment_verification = (
                deployment_verification_reference(deployment_verification)
            )
        self._committed = True

    def _verify_managed_precondition(self, path: Path) -> None:
        if self._journal is None:
            return
        row = self._journal.state["entries"].get(str(path))
        if (
            row is not None
            and (row.get("managed") or row.get("strict_preimage"))
            and path_state(path) not in row["allowed"]
        ):
            mark_mutation_conflict(path)
            raise OSError(
                f"External publication conflict; preserving current object: {path}"
            )

    def rollback(self) -> None:
        if self._journal is not None:
            self._journal._assert_owner()
            self._journal.reconcile_fallbacks()
            # If a no-clobber move became visible but its final sync failed,
            # its durable intent still owns the original inode at the backup.
            for source in self._snapshots:
                recorded = self._journal.state["moves"].get(str(source))
                if recorded is None or source in self._moves:
                    continue
                backup = Path(recorded)
                self._witnesses[source].verify()
                if lexists(backup):
                    if not self._snapshots[source].matches_original(
                        PathSnapshot.capture(backup, move_only=True)
                    ):
                        self._conflicted.add(source)
                    else:
                        self._moves[source] = backup
        failures: list[str] = []
        self._rolling_back = True
        for path, snapshot in reversed(list(self._snapshots.items())):
            try:
                witness = self._witnesses[path]
                witness.verify()
                if path in self._conflicted:
                    raise OSError(
                        f"External publication conflict; preserving current object: {path}"
                    )
                if path in self._moves:
                    backup = self._moves[path]
                    if not lexists(backup):
                        raise OSError(f"Original backup missing: {backup}")
                    if not snapshot.matches_original(
                        PathSnapshot.capture(backup, move_only=True)
                    ):
                        raise OSError(f"Original backup changed: {backup}")
                    self._verify_managed_precondition(path)
                    with BoundDirectory(witness) as parent:
                        parent.remove(path.name)
                        parent.verify()
                        mutation_intent({path: snapshot_record(snapshot)})
                        with rename_context(backup, path):
                            rename_noreplace(parent.fd, backup.name, path.name)
                        sync_directory(parent.fd)
                        mutation_finish([path])
                    if not snapshot.matches_original(
                        PathSnapshot.capture(path, move_only=True)
                    ):
                        raise OSError(f"Restored backup readback differs: {path}")
                    if self._journal is not None:
                        self._journal.state["moves"].pop(str(path), None)
                        self._journal.save()
                elif PathSnapshot.capture(path, move_only=True) != snapshot:
                    self._verify_managed_precondition(path)
                    if snapshot.kind == "directory-move":
                        raise OSError(
                            f"Directory changed without a recorded backup: {path}"
                        )
                    snapshot.restore(path, witness)
            except (OSError, ValueError) as exc:
                failures.append(f"{path}: {exc}")
        for parent in sorted(
            self._missing_parents, key=lambda p: len(p.parts), reverse=True
        ):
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
                            for active in _active_transactions():
                                for observed in (
                                    *active._witnesses.values(),
                                    *active._directory_witnesses.values(),
                                    *active._missing_parents.values(),
                                ):
                                    if observed.observed.get(parent) == identity(info):
                                        observed.removed.add(parent)
            except FileNotFoundError:
                pass
            except OSError as exc:
                if exc.errno not in {errno.ENOTEMPTY, errno.EEXIST}:
                    failures.append(f"{parent}: {exc}")
        self._rolling_back = False
        if failures:
            raise OSError("Transaction rollback incomplete: " + "; ".join(failures))

    def __exit__(self, exc_type, exc, tb) -> bool:
        try:
            with cleanup_scope():
                return self._exit_protected(exc_type, exc, tb)
        finally:
            if self._signal_guard is not None:
                self._signal_guard.__exit__(None, None, None)

    def _exit_protected(self, exc_type, exc, tb) -> bool:
        if self._journal is not None:
            self._journal._assert_owner()
        try:
            if isinstance(exc, PublicationConflict):
                mark_mutation_conflict(exc.path)
            if exc_type is not None or not self._committed:
                self.rollback()
                phase = "rolled-back"
            else:
                phase = "committed"
                if self._parent is not None:
                    self._parent._moves.update(self._moves)
        except BaseException:
            phase = None
            raise
        finally:
            try:
                if self._owns_journal and self._journal is not None:
                    self._journal.close(phase)
            finally:
                if self._active_token is not None:
                    _active.reset(self._active_token)
                if self._token is not None:
                    _collecting.reset(self._token)
        return False


def _journals_for(paths: Iterable[Path]) -> list[TransactionJournal]:
    absolute = {Path(os.path.abspath(p)) for p in paths}
    result = []
    for transaction in _active_transactions():
        journal = transaction._journal
        if (
            journal is not None
            and journal not in result
            and any(
                str(p) in journal.state["entries"] or str(p) in journal.state["parents"]
                for p in absolute
            )
        ):
            result.append(journal)
    return result


@contextmanager
def mutation_scope(paths: Iterable[Path]):
    """Give standalone mutators the same reservation and rollback boundary."""
    checkpoint()
    paths = transaction_roots(paths)
    journals = _journals_for(paths)
    if any(all(str(p) in j.state["entries"] for p in paths) for j in journals):
        yield
    else:
        primary = None
        try:
            with FilesystemTransaction(paths) as transaction:
                try:
                    yield
                except PublicationConflict as exc:
                    primary = exc
                    raise
                transaction.commit()
        except OSError as exc:
            # The rollback conflict retains its journal; callers still get
            # the original no-clobber error and its rollback failure cause.
            if primary is not None and exc is not primary:
                raise primary from exc
            raise


# Explicit lexical paths accompany native dirfd rename calls. The context
# preserves the public three-argument rename API and does not infer authority
# from a temporary file's name.
_rename_paths: ContextVar[tuple[Path, Path] | None] = ContextVar(
    "dotcli_rename_paths", default=None
)


@contextmanager
def rename_context(source: Path, destination: Path):
    token = _rename_paths.set((source, destination))
    try:
        yield
    finally:
        _rename_paths.reset(token)


def fallback_begin() -> list[tuple[TransactionJournal, str]]:
    paths = _rename_paths.get()
    if paths is None:
        return []
    source, destination = paths
    result = []
    for journal in _journals_for(paths):
        identifier = journal.fallback_intent(source, destination)
        result.append((journal, identifier))
    return result


def fallback_end(
    records: list[tuple[TransactionJournal, str]], *, failed_link: bool = False
) -> None:
    for journal, identifier in records:
        journal.fallback_complete(identifier, failed_link=failed_link)


def _absent_state() -> dict:
    return snapshot_record(PathSnapshot(kind="absent"))


def mutation_intent(changes: dict[Path, dict]) -> None:
    if not any(tx._rolling_back for tx in _active_transactions()):
        checkpoint()
        from .config_revisions import verify_observed

        verify_observed(changes)
    changes = {Path(os.path.abspath(p)): value for p, value in changes.items()}
    for journal in _journals_for(changes):
        try:
            journal.transition(
                changes,
                direct_rollback=any(
                    tx._journal is journal and tx._rolling_back
                    for tx in _active_transactions()
                ),
            )
        except PublicationConflict as exc:
            mark_mutation_conflict(exc.path)
            raise


def mutation_finish(paths: Iterable[Path]) -> None:
    paths = [Path(os.path.abspath(p)) for p in paths]
    from .config_revisions import refresh_published, verify_native_postimage

    postimages = {}
    for journal in _journals_for(paths):
        states = {p: path_state(p) for p in paths if str(p) in journal.state["entries"]}
        for path, observed in states.items():
            verify_native_postimage(
                path, observed, journal.state["entries"][str(path)]["allowed"]
            )
        journal.transition(states, finish=True)
        postimages.update(states)
    refresh_published(
        paths,
        rolling_back=any(tx._rolling_back for tx in _active_transactions()),
        postimages=postimages,
    )


def stage_intent(target: Path, temporary: Path, inode=None) -> None:
    for journal in _journals_for([target]):
        journal.stage(temporary, inode)


def stage_finished(target: Path, temporary: Path) -> None:
    for journal in _journals_for([target]):
        if lexists(temporary):
            mark_mutation_conflict(target)
            raise OSError(f"Staged object still exists; preserving {temporary}")
        journal.unstage(temporary)


def stage_creation_failed(
    target: Path, temporary: Path, parent: BoundDirectory
) -> None:
    """Forget an uncreated candidate only under its original parent witness.

    A failed creation must not strand a reservation when no object exists.
    A competing name (or an unverified parent) keeps the recovery evidence.
    """
    parent.verify()
    if parent.stat(temporary.name) is None:
        stage_finished(target, temporary)


def ensure_transaction_directory(path: Path) -> None:
    path = Path(os.path.abspath(path))
    if path.is_dir():
        return
    if not _journals_for([path]):
        with FilesystemTransaction([], directories=[path]) as transaction:
            ensure_transaction_directory(path)
            transaction.commit()
        return
    ensure_transaction_directory(path.parent)
    witness = ParentWitness.capture(path.parent)
    temp = path.with_name(f".dotcli-dir-{uuid.uuid4().hex}.tmp")
    with BoundDirectory(witness) as bound:
        try:
            stage_intent(path, temp)
            os.mkdir(temp.name, dir_fd=bound.fd)
        except BaseException:
            stage_creation_failed(path, temp, bound)
            raise
        created = bound.stat(temp.name)
        if created is None:
            stage_creation_failed(path, temp, bound)
            raise OSError("Scaffold candidate missing")
        inode = identity(created)
        try:
            stage_intent(path, temp, inode)
            for journal in _journals_for([path]):
                journal.directory_created(path, inode)
            rename_noreplace(bound.fd, temp.name, path.name)
            sync_directory(bound.fd)
        finally:
            if (
                bound.stat(temp.name) is not None
                and identity(bound.stat(temp.name)) == inode
            ):
                bound.remove(temp.name)
            stage_finished(path, temp)


def transaction_unlink(path: Path, *, missing_ok: bool = False) -> None:
    with mutation_scope([path]):
        _transaction_unlink(path, missing_ok=missing_ok)


def _transaction_unlink(path: Path, *, missing_ok: bool = False) -> None:
    path = Path(os.path.abspath(path))
    if not lexists(path):
        if missing_ok:
            return
        raise FileNotFoundError(path)
    if stat.S_ISDIR(path.lstat().st_mode):
        raise IsADirectoryError(path)
    with BoundDirectory(verify_mutation_parent(path)) as parent:
        parent.remove(path.name)


def transaction_move(source: Path, destination: Path) -> None:
    with mutation_scope([source, destination]):
        _transaction_move(source, destination)


def _transaction_move(source: Path, destination: Path) -> None:
    source, destination = (Path(os.path.abspath(p)) for p in (source, destination))
    ensure_transaction_directory(destination.parent)
    src_witness, dst_witness = verify_mutation_parent(source), verify_mutation_parent(
        destination
    )
    with BoundDirectory(src_witness) as src, BoundDirectory(dst_witness) as dst:
        original = PathSnapshot.capture(source)
        if lexists(destination):
            raise PublicationConflict(destination)
        mutation_intent(
            {source: _absent_state(), destination: snapshot_record(original)}
        )
        try:
            # Preserve the source inode on the same filesystem; cross-device
            # movement uses staged publication and a separate recorded removal.
            if src_witness.physical_parent == dst_witness.physical_parent:
                with rename_context(source, destination):
                    rename_noreplace(src.fd, source.name, destination.name)
                sync_directory(src.fd)
            else:
                try:
                    with rename_context(source, destination):
                        rename_noreplace(
                            src.fd, source.name, destination.name, dst_fd=dst.fd
                        )
                    sync_directory(dst.fd)
                    sync_directory(src.fd)
                except OSError as exc:
                    if exc.errno != errno.EXDEV:
                        raise
                    original.restore(destination, dst_witness)
                    if not original.matches_original(PathSnapshot.capture(source)):
                        raise PublicationConflict(source)
                    src.remove(source.name)
        except PublicationConflict as exc:
            mark_mutation_conflict(exc.path)
            raise
        mutation_finish([source, destination])


def transaction_chmod(path: Path, mode: int) -> None:
    with mutation_scope([path]):
        _transaction_chmod(path, mode)


def _transaction_chmod(path: Path, mode: int) -> None:
    path = Path(os.path.abspath(path))
    snapshot = PathSnapshot.capture(path)
    if snapshot.metadata is None or snapshot.kind != "file":
        raise ValueError(f"Expected regular chmod target: {path}")
    mode = stat.S_IMODE(mode)
    expected = replace(
        snapshot, mode=mode, metadata=replace(snapshot.metadata, mode=mode)
    )
    witness = verify_mutation_parent(path)
    witness.verify()
    fd = open_regular(path, path.lstat())
    try:
        mutation_intent({path: snapshot_record(expected)})
        before = PathSnapshot.capture(path)
        if (
            not snapshot.matches_original(before)
            or identity(os.fstat(fd)) != snapshot.identity
        ):
            raise PublicationConflict(path)
        os.fchmod(fd, mode)
        os.fsync(fd)
        witness.verify()
        if not expected.matches_original(PathSnapshot.capture(path)):
            raise PublicationConflict(path)
        mutation_finish([path])
    finally:
        os.close(fd)


def recover_transaction(identifier: str) -> dict:
    """Resume a rollback; unknown competing changes are never overwritten."""
    checkpoint()
    with cleanup_scope():
        return _recover_transaction(identifier)


def _recover_transaction(identifier: str) -> dict:
    journal = TransactionJournal.open(identifier)
    phase = None
    token = None
    try:
        state = journal.state
        if state["phase"] in {"committed", "rolled-back"}:
            return {"id": identifier, "phase": state["phase"], "replayed": False}
        journal.verify_reservations()
        # Verify all preimages before changing even a partially linked name.
        for row in state["entries"].values():
            journal.backup(row)
        journal.reconcile_fallbacks()
        transaction = FilesystemTransaction([])
        journal.recovering = True
        transaction._journal = journal
        for path_text, row in state["entries"].items():
            path = Path(path_text)
            transaction._guard(path)
            witness = witness_from_record(row["witness"])
            if witness.parent != path.parent:
                raise ValueError("Transaction witness path mismatch")
            snapshot = journal.backup(row)
            transaction._snapshots[path] = snapshot
            transaction._witnesses[path] = witness
            # Never adopt a newly appearing parent by path alone.
            for parent_text, parent in state["parents"].items():
                candidate = Path(parent_text)
                if (candidate == path.parent or candidate in path.parents) and lexists(
                    candidate
                ):
                    if parent["identity"] is None or tuple(
                        parent["identity"]
                    ) != identity(candidate.lstat()):
                        transaction._conflicted.add(path)
                    else:
                        witness.observed[candidate] = tuple(parent["identity"])
            try:
                witness.verify()
                if path_state(path) not in row["allowed"]:
                    transaction._conflicted.add(path)
            except (OSError, ValueError):
                transaction._conflicted.add(path)
        transaction._conflicted.update(Path(p) for p in state["conflicts"])
        for source_text, backup_text in state["moves"].items():
            source, backup = Path(source_text), Path(backup_text)
            if source not in transaction._snapshots or backup.parent != source.parent:
                raise ValueError("Invalid recorded backup move")
            original = transaction._snapshots[source]
            if lexists(backup):
                if original.matches_original(
                    PathSnapshot.capture(backup, move_only=True)
                ):
                    transaction._moves[source] = backup
                else:
                    transaction._conflicted.add(source)
            elif not original.matches_original(
                PathSnapshot.capture(source, move_only=True)
            ):
                transaction._conflicted.add(source)
        for parent_text, row in state["parents"].items():
            parent = Path(parent_text)
            if not lexists(parent):
                continue
            if row["identity"] is None or tuple(row["identity"]) != identity(
                parent.lstat()
            ):
                raise OSError(f"Unverified scaffold directory; preserving {parent}")
            witness = witness_from_record(row["witness"])
            for p, r in state["parents"].items():
                if Path(p) in parent.parents and r["identity"] is not None:
                    witness.observed[Path(p)] = tuple(r["identity"])
            transaction._missing_parents[parent] = witness
        # Clean abandoned publication candidates only when their recorded
        # identity still matches. A crash before identity recording refuses.
        for name, stage in list(state["staged"].items()):
            path = Path(name)
            if lexists(path):
                inode = stage["identity"]
                witness = witness_from_record(stage["witness"])
                witness.verify()
                if (
                    witness.parent != path.parent
                    or inode is None
                    or identity(path.lstat()) != tuple(inode)
                ):
                    raise OSError(f"Unverified staged object; preserving {path}")
                with BoundDirectory(witness) as parent:
                    parent.remove(path.name)
            journal.unstage(path)
        token = _active.set((*_active_transactions(), transaction))
        transaction.rollback()
        phase = "rolled-back"
        return {"id": identifier, "phase": phase, "replayed": False}
    finally:
        if token is not None:
            _active.reset(token)
        journal.close(phase)
