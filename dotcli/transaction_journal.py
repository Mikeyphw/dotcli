"""Private, crash-durable evidence for exact-leaf filesystem transactions.

The journal is written before a mutation can become visible. Recovery does not
assume that an arbitrary change to a declared path belongs to DotCLI. Resource reservations persist until a verified terminal journal transition.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import stat
import threading
import uuid
from pathlib import Path
from typing import Any

from dotcli.runtime_context import runtime_home

from .paths import state_root
from .state_storage import namespace_key, valid_namespace

_SCHEMA = "dotcli.filesystem-transaction.v1"
_ID = re.compile(r"[0-9a-f]{32}\Z")


def _sync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _private_directory(path: Path, *, create: bool = False) -> None:
    if create:
        missing = []
        current = path
        while not current.exists():
            missing.append(current)
            current = current.parent
        for directory in reversed(missing):
            directory.mkdir(mode=0o700, exist_ok=True)
            _sync_dir(directory.parent)
    info = path.lstat()
    if (
        not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.geteuid()
        or stat.S_IMODE(info.st_mode) & 0o077
    ):
        raise PermissionError(f"Transaction journal directory is not private: {path}")


def journal_root() -> Path:
    return Path(os.path.abspath(state_root(runtime_home()) / "transactions"))


def _read_private(path: Path) -> bytes:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.geteuid()
            or info.st_nlink != 1
            or stat.S_IMODE(info.st_mode) & 0o077
        ):
            raise PermissionError(f"Transaction journal file is not private: {path}")
        return stream.read()


def _atomic_private(path: Path, data: bytes) -> None:
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        _sync_dir(path.parent)
    finally:
        temporary.unlink(missing_ok=True)


def _json(data: Any) -> bytes:
    return json.dumps(
        data, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False
    ).encode("ascii")


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _unb64(data: str) -> bytes:
    return base64.b64decode(data, validate=True)


def snapshot_record(snapshot, *, include_data: bool = False) -> dict:
    meta = snapshot.metadata
    result = {
        "kind": snapshot.kind,
        "mode": snapshot.mode,
        "identity": list(snapshot.identity) if snapshot.identity else None,
        "links": snapshot.links,
        "link_target": snapshot.link_target,
        "sha256": hashlib.sha256(snapshot.data).hexdigest(),
        "metadata": (
            None
            if meta is None
            else {
                "mode": meta.mode,
                "uid": meta.uid,
                "gid": meta.gid,
                "mtime_ns": meta.mtime_ns,
                "xattrs": (
                    None
                    if meta.xattrs is None
                    else [[name, _b64(value)] for name, value in meta.xattrs]
                ),
            }
        ),
    }
    if include_data:
        result["data"] = _b64(snapshot.data)
        if meta is not None:
            result["metadata"]["atime_ns"] = meta.atime_ns
    return result


def snapshot_from_record(record: dict):
    from .asset_transactions import PathSnapshot
    from .filesystem_integrity import FileMetadata

    data = _unb64(record["data"])
    if hashlib.sha256(data).hexdigest() != record["sha256"]:
        raise ValueError("Transaction backup hash mismatch")
    meta = record["metadata"]
    metadata = (
        None
        if meta is None
        else FileMetadata(
            mode=meta["mode"],
            uid=meta["uid"],
            gid=meta["gid"],
            atime_ns=meta["atime_ns"],
            mtime_ns=meta["mtime_ns"],
            xattrs=(
                None
                if meta["xattrs"] is None
                else tuple((name, _unb64(value)) for name, value in meta["xattrs"])
            ),
        )
    )
    return PathSnapshot(
        kind=record["kind"],
        mode=record["mode"],
        data=data,
        link_target=record["link_target"],
        identity=None if record["identity"] is None else tuple(record["identity"]),
        metadata=metadata,
        links=record["links"],
    )


def path_state(path: Path) -> dict:
    from .asset_transactions import PathSnapshot

    return snapshot_record(PathSnapshot.capture(path, move_only=True))


def witness_record(witness) -> dict:
    return {
        "parent": str(witness.parent),
        "anchor": str(witness.anchor),
        "physical": str(witness.physical),
        "identity": list(witness.anchor_identity),
        "observed": {str(p): list(i) for p, i in witness.observed.items()},
        "removed": [str(p) for p in sorted(witness.removed)],
    }


def witness_from_record(row: dict):
    from .filesystem_integrity import ParentWitness

    return ParentWitness(
        Path(row["parent"]),
        Path(row["anchor"]),
        Path(row["physical"]),
        tuple(row["identity"]),
        {Path(p): tuple(i) for p, i in row["observed"].items()},
        {Path(p) for p in row["removed"]},
    )


# flock is attached to the open file description, not the Python object.
# A fork child must not retain the parent's lease or write its journal.
_owned_lock_fds: set[int] = set()


def _release_lock(fd: int) -> None:
    _owned_lock_fds.discard(fd)
    os.close(fd)


def _after_fork() -> None:
    for fd in tuple(_owned_lock_fds):
        _release_lock(fd)


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_after_fork)


def _lock(path: Path, *, create: bool = False, blocking: bool = False) -> int:
    import fcntl

    flags = os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
    if create:
        flags |= os.O_CREAT | os.O_EXCL
    fd = os.open(path, flags, 0o600)
    _owned_lock_fds.add(fd)
    try:
        info = os.fstat(fd)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.geteuid()
            or info.st_nlink != 1
            or stat.S_IMODE(info.st_mode) & 0o077
        ):
            raise PermissionError("Unsafe transaction journal lock")
        fcntl.flock(fd, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
    except BaseException:
        _release_lock(fd)
        raise
    return fd


_VERIFICATION_DIGESTS = frozenset(
    {
        "fingerprint",
        "desired_fingerprint",
        "observed_plan_fingerprint",
        "applied_plan_fingerprint",
    }
)


def deployment_verification_reference(report: dict) -> dict:
    """Keep only public structural identities, never private witness data."""
    if (
        report.get("schema") != "dotcli.deployment-verification.v1"
        or report.get("status") != "verified"
    ):
        raise ValueError("A successful deployment verification is required")
    checks = report.get("checks")
    if (
        not isinstance(checks, list)
        or not checks
        or any(
            not isinstance(row, dict) or row.get("status") != "verified"
            for row in checks
        )
        or report.get("counts") != {"verified": len(checks)}
        or report.get("fingerprint")
        != hashlib.sha256(
            _json({key: value for key, value in report.items() if key != "fingerprint"})
        ).hexdigest()
    ):
        raise ValueError("Deployment verification report is incomplete or inconsistent")
    reference = {key: report.get(key) for key in _VERIFICATION_DIGESTS}
    reference["schema"] = report["schema"]
    _validate_deployment_verification(reference)
    return reference


def _validate_deployment_verification(reference):
    if (
        not isinstance(reference, dict)
        or set(reference) != _VERIFICATION_DIGESTS | {"schema"}
        or reference["schema"] != "dotcli.deployment-verification.v1"
        or any(
            not isinstance(reference[key], str)
            or not re.fullmatch(r"[0-9a-f]{64}", reference[key])
            for key in _VERIFICATION_DIGESTS
        )
    ):
        raise ValueError("Invalid deployment verification reference")


def _load_state(directory: Path) -> dict:
    _private_directory(directory)
    envelope = json.loads(_read_private(directory / "journal.json"))
    state = envelope["state"]
    if (
        state["schema"] != _SCHEMA
        or state["id"] != directory.name
        or hashlib.sha256(_json(state)).hexdigest() != envelope["sha256"]
    ):
        raise ValueError("Transaction journal identity or integrity mismatch")
    if "namespace" in state and not valid_namespace(state["namespace"]):
        raise ValueError("Invalid transaction namespace")
    if state["phase"] not in {"active", "committed", "rolled-back"}:
        raise ValueError("Unknown transaction journal phase")
    if "deployment_verification" in state:
        _validate_deployment_verification(state["deployment_verification"])
        if state["phase"] != "committed":
            raise ValueError("Verification reference requires committed transaction")
    return state


class TransactionJournal:
    def __init__(self, directory: Path, lock: int, state: dict):
        self.directory, self.lock, self.state = directory, lock, state
        self.recovering = False
        self.owner_pid = os.getpid()
        self.owner_thread = threading.get_ident()
        self.closed = False
        self.pending_deployment_verification = None

    @classmethod
    def create(cls):
        from .resource_locks import admission

        root = journal_root()
        with admission(root):
            identifier = uuid.uuid4().hex
            directory = root / identifier
            directory.mkdir(mode=0o700)
            _sync_dir(root)
            lock = _lock(directory / "lock", create=True)
            journal = cls(
                directory,
                lock,
                {
                    "schema": _SCHEMA,
                    "id": identifier,
                    "phase": "active",
                    "entries": {},
                    "parents": {},
                    "moves": {},
                    "staged": {},
                    "conflicts": [],
                    "resources": [],
                    "fallbacks": {},
                },
            )
            try:
                from .execution_coordinator import current_execution_identifier

                namespace = namespace_key()
                if namespace is not None:
                    journal.state["namespace"] = namespace
                execution_id = current_execution_identifier()
                if execution_id is not None:
                    journal.state["execution_id"] = execution_id
                journal.save()
            except BaseException:
                _release_lock(lock)
                raise
        return journal

    @classmethod
    def open(cls, identifier: str, *, shared: bool = False):
        if not _ID.fullmatch(identifier):
            raise ValueError("Invalid transaction ID")
        root = journal_root()
        _private_directory(root)
        directory = root / identifier
        _private_directory(directory)
        lock = _lock(directory / "lock")
        try:
            state = _load_state(directory)
            if (
                not shared
                and "namespace" in state
                and state["namespace"] != namespace_key()
            ):
                raise PermissionError(
                    "Transaction belongs to a different runtime namespace"
                )
            return cls(directory, lock, state)
        except BaseException:
            _release_lock(lock)
            raise

    def is_owner(self) -> bool:
        return (
            not self.closed
            and self.owner_pid == os.getpid()
            and self.owner_thread == threading.get_ident()
            and self.lock in _owned_lock_fds
        )

    def _assert_owner(self) -> None:
        if not self.is_owner():
            raise RuntimeError("Transaction lease does not belong to this process")

    def save(self) -> None:
        self._assert_owner()
        _private_directory(self.directory)
        _atomic_private(
            self.directory / "journal.json",
            _json(
                {
                    "state": self.state,
                    "sha256": hashlib.sha256(_json(self.state)).hexdigest(),
                }
            ),
        )

    def reserve(self, paths) -> None:
        self._assert_owner()
        from .resource_locks import admission, check_reservations, resource_rows

        root = self.directory.parent
        with admission(root):
            resources = resource_rows(paths)
            check_reservations(root, self.state["id"], resources)
            old = self.state.get("resources", [])
            self.state["resources"] = old + [row for row in resources if row not in old]
            self.save()

    def verify_reservations(self) -> None:
        self._assert_owner()
        from .resource_locks import admission, check_reservations, recorded_resources

        with admission(self.directory.parent):
            check_reservations(
                self.directory.parent, self.state["id"], recorded_resources(self.state)
            )

    def add(self, transaction) -> None:
        for path, snapshot in transaction._snapshots.items():
            key = str(path)
            if key in self.state["entries"]:
                continue
            root = journal_root().resolve()
            physical = path.parent.resolve() / path.name
            if physical == root or physical in root.parents or root in physical.parents:
                raise ValueError("Transaction may not modify its recovery store")
            data = _json(snapshot_record(snapshot, include_data=True))
            name = f"backup-{len(self.state['entries']):08d}.json"
            _atomic_private(self.directory / name, data)
            self.state["entries"][key] = {
                "backup": name,
                "sha256": hashlib.sha256(data).hexdigest(),
                "witness": witness_record(transaction._witnesses[path]),
                "allowed": [snapshot_record(snapshot)],
            }
        for path, witness in transaction._missing_parents.items():
            self.state["parents"].setdefault(
                str(path), {"witness": witness_record(witness), "identity": None}
            )
        self.save()

    def backup(self, row: dict):
        name = row["backup"]
        if not re.fullmatch(r"backup-[0-9]{8}\.json", name):
            raise ValueError("Invalid transaction backup path")
        raw = _read_private(self.directory / name)
        if hashlib.sha256(raw).hexdigest() != row["sha256"]:
            raise ValueError("Transaction backup integrity mismatch")
        return snapshot_from_record(json.loads(raw))

    def transition(
        self,
        changes: dict[Path, dict],
        *,
        finish: bool = False,
        direct_rollback: bool = False,
    ) -> None:
        modified = False
        for path, after in changes.items():
            row = self.state["entries"].get(str(path))
            if row is None:
                continue
            if finish:
                row["allowed"] = [after]
            else:
                before = path_state(path)
                if before not in row["allowed"] and (
                    self.recovering
                    or not direct_rollback
                    or row.get("managed")
                    or row.get("strict_preimage")
                ):
                    from .filesystem_integrity import PublicationConflict

                    raise PublicationConflict(path)
                row["allowed"] = [before, after]
            row["managed"] = True
            modified = True
        if modified:
            self.save()

    def fallback_intent(self, source: Path, destination: Path) -> str:
        from .filesystem_integrity import ParentWitness, PublicationConflict

        self.reserve([source, destination])
        original = path_state(source)
        if original["kind"] not in {"file", "symlink"}:
            raise ValueError("Unsupported hard-link fallback source")
        if path_state(destination)["kind"] != "absent":
            raise PublicationConflict(destination)
        identifier = uuid.uuid4().hex
        self.state.setdefault("fallbacks", {})[identifier] = {
            "source": str(source),
            "destination": str(destination),
            "original": original,
            "source_witness": witness_record(ParentWitness.capture(source.parent)),
            "destination_witness": witness_record(
                ParentWitness.capture(destination.parent)
            ),
        }
        self.save()
        return identifier

    def _fallback_paths(self, row: dict):
        source, destination = Path(row["source"]), Path(row["destination"])
        src = witness_from_record(row["source_witness"])
        dst = witness_from_record(row["destination_witness"])
        if src.parent != source.parent or dst.parent != destination.parent:
            raise ValueError("Hard-link fallback witness mismatch")
        src.verify()
        dst.verify()
        return source, destination, src, dst

    def fallback_complete(self, identifier: str, *, failed_link: bool = False) -> None:
        row = self.state["fallbacks"][identifier]
        source, destination, _, _ = self._fallback_paths(row)
        before, after = path_state(source), path_state(destination)
        original = row["original"]
        if not (
            (before == original and (after["kind"] == "absent" or failed_link))
            or (before["kind"] == "absent" and after == original)
        ):
            raise OSError("Hard-link fallback incomplete; preserving recovery record")
        self.state["fallbacks"].pop(identifier)
        self.save()

    def reconcile_fallbacks(self) -> None:
        from .filesystem_integrity import BoundDirectory, identity, sync_directory

        for identifier, row in list(self.state.get("fallbacks", {}).items()):
            source, destination, src, dst = self._fallback_paths(row)
            original = row["original"]
            before, after = path_state(source), path_state(destination)
            intermediate = dict(original, links=original["links"] + 1)
            if before == intermediate and after == intermediate:
                # Only remove the additional name when both independently
                # match the exact original inode, data, metadata and link count.
                with BoundDirectory(src) as source_dir, BoundDirectory(dst) as dest_dir:
                    if (
                        path_state(source) != intermediate
                        or path_state(destination) != intermediate
                    ):
                        raise OSError("Hard-link fallback changed during recovery")
                    current = dest_dir.stat(destination.name)
                    if (
                        current is None
                        or list(identity(current)) != original["identity"]
                    ):
                        raise OSError("Hard-link fallback destination identity changed")
                    os.unlink(destination.name, dir_fd=dest_dir.fd)
                    sync_directory(dest_dir.fd)
                    sync_directory(source_dir.fd)
            self.fallback_complete(identifier)

    def directory_created(self, path: Path, identity: tuple[int, int]) -> None:
        row = self.state["parents"].get(str(path))
        if row is not None:
            row["identity"] = list(identity)
            self.save()

    def stage(self, path: Path, identity: tuple[int, int] | None) -> None:
        from .filesystem_integrity import ParentWitness

        previous = self.state["staged"].get(str(path))
        if previous is None:
            self.reserve([path])
        witness = (
            previous["witness"]
            if previous
            else witness_record(ParentWitness.capture(path.parent))
        )
        self.state["staged"][str(path)] = {
            "identity": None if identity is None else list(identity),
            "witness": witness,
        }
        self.save()

    def unstage(self, path: Path) -> None:
        if str(path) in self.state["staged"]:
            self.state["staged"].pop(str(path))
            self.save()

    def close(self, phase: str | None = None, *, cleanup: bool = True) -> None:
        self._assert_owner()
        try:
            if phase is not None:
                if self.state.get("fallbacks") or self.state["staged"]:
                    raise OSError(
                        "Transaction has unresolved publication evidence; recovery required"
                    )
                self.state["phase"] = phase
                if (
                    phase == "committed"
                    and self.pending_deployment_verification is not None
                ):
                    _validate_deployment_verification(
                        self.pending_deployment_verification
                    )
                    self.state["deployment_verification"] = (
                        self.pending_deployment_verification
                    )
                elif phase != "committed":
                    self.state.pop("deployment_verification", None)
                self.state["path_count"] = len(self.state["entries"])
                for key in ("entries", "parents", "moves", "staged", "fallbacks"):
                    self.state[key] = {}
                self.state["conflicts"] = []
                self.state["resources"] = []
                self.save()
            if cleanup and self.state["phase"] in {"committed", "rolled-back"}:
                # Also finish cleanup when reopening after an interrupted close.
                for name in self.directory.iterdir():
                    if re.fullmatch(r"backup-[0-9]{8}\.json", name.name):
                        name.unlink()
                _sync_dir(self.directory)
        finally:
            self.closed = True
            _release_lock(self.lock)


def list_transactions(*, shared: bool = False) -> list[dict]:
    root = journal_root()
    if not root.exists():
        return []
    _private_directory(root)
    result = []
    for directory in sorted(root.iterdir()):
        if not _ID.fullmatch(directory.name):
            continue
        # Keep one global barrier for all resources, but never project a
        # foreign namespaced journal through the repository's inspection API.
        if not shared:
            try:
                state = _load_state(directory)
                if "namespace" in state and state["namespace"] != namespace_key():
                    continue
            except (OSError, ValueError, KeyError):
                pass  # Preserve unreadable/ambiguous recovery evidence.
        try:
            journal = TransactionJournal.open(directory.name, shared=shared)
        except BlockingIOError:
            result.append({"id": directory.name, "phase": "running"})
            continue
        except (OSError, ValueError, KeyError):
            result.append({"id": directory.name, "phase": "unreadable"})
            continue
        try:
            result.append(
                {
                    "id": directory.name,
                    "phase": journal.state["phase"],
                    "paths": journal.state.get(
                        "path_count", len(journal.state["entries"])
                    ),
                    **(
                        {
                            "deployment_verification": journal.state[
                                "deployment_verification"
                            ]
                        }
                        if "deployment_verification" in journal.state
                        else {}
                    ),
                }
            )
        finally:
            journal.close(cleanup=False)
    return result
