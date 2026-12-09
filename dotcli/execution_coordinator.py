"""Cross-interface admission for live DotCLI operations.

The coarse, per-state-root lease protects multi-step operations, not just
individual filesystem leaves. A durable marker survives process death. It is
not operation history, nor evidence that external effects were rolled back.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from . import transaction_journal as journal
from .cancellation import (
    OperationCancelled,
    checkpoint,
    cleanup_scope,
    defer_signals,
    ensure_cancellation_scope,
    supervision_failure,
)
from .errors import ValidationError
from .subprocess_supervision import SupervisionError

_SCHEMA = "dotcli.execution-reservation.v1"
_ID = re.compile(r"[a-f0-9]{32}\Z")
_LABEL = re.compile(r"[a-z][a-z0-9 -]{0,63}\Z")


def execution_root() -> Path:
    return journal.journal_root().parent / "execution"


def _lock(root: Path) -> int:
    journal._private_directory(root, create=True)
    path = root / "admission.lock"
    try:
        try:
            return journal._lock(path, create=True)
        except FileExistsError:
            return journal._lock(path)
    except BlockingIOError as exc:
        raise ValidationError(
            "Another live mutating operation is already running."
        ) from exc


def _read(root: Path) -> dict | None:
    try:
        raw = journal._read_private(root / "active.json")
    except FileNotFoundError:
        return None
    row = json.loads(raw)
    if (
        not isinstance(row, dict)
        or set(row) != {"schema", "id", "interface", "action", "pid"}
        or row["schema"] != _SCHEMA
        or not isinstance(row["id"], str)
        or not _ID.fullmatch(row["id"])
        or row["interface"] not in {"cli", "web"}
        or not isinstance(row["action"], str)
        or not _LABEL.fullmatch(row["action"])
        or type(row["pid"]) is not int
        or row["pid"] <= 0
    ):
        raise ValidationError(
            "Invalid execution reservation; inspect the private state store."
        )
    return row


def _clear(root: Path, identifier: str) -> None:
    row = _read(root)
    if row is None or row["id"] != identifier:
        raise ValidationError(
            "Execution reservation identity changed; refusing to clear it."
        )
    (root / "active.json").unlink()
    try:
        journal._sync_dir(root)
    except OSError:
        # Best-effort restoration if durable retirement itself failed. Never
        # report reconciliation as successful after a failed fsync.
        journal._atomic_private(root / "active.json", journal._json(row))
        raise


class ExecutionLease:
    def __init__(self, root: Path, fd: int, identifier: str):
        self.root, self.fd, self.identifier = root, fd, identifier
        self.pid = os.getpid()
        self.closed = False

    @classmethod
    def acquire(cls, interface: str, action: str, *, identifier: str | None = None):
        identifier = identifier or uuid.uuid4().hex
        if (
            interface not in {"cli", "web"}
            or not _LABEL.fullmatch(action)
            or not _ID.fullmatch(identifier)
        ):
            raise ValidationError("Invalid execution reservation identity.")
        root = execution_root()
        fd = _lock(root)
        try:
            row = _read(root)
            if row is not None:
                raise ValidationError(
                    f"Operation {row['id']} requires reconciliation before another live mutation."
                )
            if unresolved_transactions():
                raise ValidationError(
                    "Recover unresolved filesystem transactions before another live mutation."
                )
            journal._atomic_private(
                root / "active.json",
                journal._json(
                    {
                        "schema": _SCHEMA,
                        "id": identifier,
                        "interface": interface,
                        "action": action,
                        "pid": os.getpid(),
                    }
                ),
            )
            return cls(root, fd, identifier)
        except BaseException:
            journal._release_lock(fd)
            raise

    def finish(self, *, uncertain: bool = False) -> None:
        # The admission descriptor can be transferred to the actual Web
        # worker thread, but a forked child cannot use or close its parent's fd.
        if self.pid != os.getpid() or self.closed:
            raise ValidationError(
                "Execution reservation does not belong to this process."
            )
        try:
            if not uncertain:
                _clear(self.root, self.identifier)
        finally:
            self.closed = True
            journal._release_lock(self.fd)


_execution: ContextVar[tuple[int, str] | None] = ContextVar(
    "dotcli_execution", default=None
)


def current_execution_identifier() -> str | None:
    binding = _execution.get()
    return binding[1] if binding is not None and binding[0] == os.getpid() else None


@contextmanager
def execution_scope(lease: ExecutionLease):
    if lease.closed or lease.pid != os.getpid():
        raise ValidationError("Cannot bind an inactive execution reservation.")
    marker = _execution.set((os.getpid(), lease.identifier))
    try:
        yield
    finally:
        _execution.reset(marker)


def unresolved_transactions(
    *, identifier: str | None = None, include_running: bool = False
) -> bool:
    try:
        for row in journal.list_transactions():
            phase = row["phase"]
            if phase in {"committed", "rolled-back"}:
                continue
            if phase != "running" or include_running:
                return True
            if identifier is not None:
                try:
                    state = journal._load_state(journal.journal_root() / row["id"])
                except FileNotFoundError:
                    # A lock acquired before manifest publication cannot yet
                    # mutate; concurrent history/previews do not own this lease.
                    continue
                if state.get("execution_id") == identifier:
                    return True
        return False
    except Exception:  # noqa: BLE001 - fail closed on every journal inspection error
        # A failed journal inspection cannot authorize another mutation.
        return True


def execution_status() -> dict:
    root = execution_root()
    if not os.path.lexists(root):
        return {"status": "idle", "operation": None}
    try:
        fd = _lock(root)
    except ValidationError:
        # No recovery authorization is inferred from this observational read.
        return {"status": "running", "operation": _read(root)}
    try:
        row = _read(root)
        return {"status": "recovery-required" if row else "idle", "operation": row}
    finally:
        journal._release_lock(fd)


def reconcile_execution(identifier: str) -> dict:
    if not _ID.fullmatch(identifier):
        raise ValidationError("An exact execution reservation ID is required.")
    root = execution_root()
    with defer_signals():
        fd = _lock(root)
    try:
        checkpoint()
        row = _read(root)
        if row is None or row["id"] != identifier:
            raise ValidationError("No stopped execution reservation matches that ID.")
        if unresolved_transactions(include_running=True):
            raise ValidationError(
                "Recover unresolved filesystem transactions before acknowledging execution reconciliation."
            )
        with cleanup_scope():
            _clear(root, identifier)
        return {
            "status": "reconciled",
            "id": identifier,
            "external_effects_verified": False,
        }
    finally:
        with cleanup_scope():
            journal._release_lock(fd)


@contextmanager
def recovery_admission():
    """Allow explicit journal rollback under the same gate, even if stale."""
    with defer_signals():
        fd = _lock(execution_root())
    try:
        checkpoint()
        yield
    finally:
        with cleanup_scope():
            journal._release_lock(fd)


@contextmanager
def coordinated_execution(interface: str, action: str):
    with (
        ensure_cancellation_scope(),
        _coordinated_execution(interface, action) as lease,
    ):
        yield lease


@contextmanager
def _coordinated_execution(interface: str, action: str):
    with defer_signals():
        lease = ExecutionLease.acquire(interface, action)
    uncertain = True
    try:
        with execution_scope(lease):
            checkpoint()
            yield lease
    except OperationCancelled as exc:
        uncertain = exc.recovery_required or unresolved_transactions(
            identifier=lease.identifier
        )
        if uncertain and not exc.recovery_required:
            raise OperationCancelled(
                recovery_required=True, completed=exc.completed
            ) from exc
        raise
    except Exception as exc:
        # Failed rollback must retain the admission marker even if a lower
        # layer replaced the original cancellation exception.
        uncertain = (
            supervision_failure() is not None
            or isinstance(exc, SupervisionError)
            and exc.recovery_required
            or unresolved_transactions(identifier=lease.identifier)
        )
        raise
    else:
        failure = supervision_failure()
        uncertain = failure is not None or unresolved_transactions(
            identifier=lease.identifier
        )
        if failure is not None:
            raise failure
        if uncertain:
            raise ValidationError(
                "Execution finished with unresolved filesystem transactions; recovery required."
            )
    finally:
        with cleanup_scope():
            lease.finish(uncertain=uncertain)


def cli_execution_mode(args) -> str:
    """Conservative classification: unreviewed commands are exclusive.

    Legacy read commands may migrate configuration. Only audited previews
    and inspection commands can bypass live-operation admission.
    """
    command = args.command
    sub = getattr(args, f"{command}_command", None)
    if command == "transaction":
        return "recovery" if sub == "recover" else "inspection"
    if command is None or command == "execution":
        return "inspection"
    if command == "git" and sub == "status":
        return "inspection"
    if getattr(args, "dry_run", False) and (
        command in {"generate", "apply"}
        or (command, sub)
        in {
            ("symlinks", "create"),
            ("host", "add"),
            ("host", "remove"),
            ("git", "push"),
            ("git", "pull"),
            ("git", "resolve"),
            ("rsync", "sync"),
            ("rsync", "exec"),
        }
    ):
        return "inspection"
    return "live"


_inspection: ContextVar[bool] = ContextVar("dotcli_execution_inspection", default=False)


def is_inspection() -> bool:
    return _inspection.get()


@contextmanager
def inspection_scope():
    """Planning/config discovery must not implicitly migrate legacy inputs."""
    marker = _inspection.set(True)
    try:
        yield
    finally:
        _inspection.reset(marker)
