"""Cross-interface admission for live DotCLI operations.

The coarse, per-state-root lease protects multi-step operations, not just
individual filesystem leaves. A durable marker survives process death. It is
not evidence that external effects were rolled back. Durable history is separate.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path

from . import operation_history as history
from . import transaction_journal as journal
from .cancellation import (
    OperationCancelled,
    batch_reconciliation_required,
    checkpoint,
    cleanup_scope,
    defer_signals,
    ensure_cancellation_scope,
    external_cancellation_scope,
    supervision_failure,
)
from .errors import ValidationError
from .execution_progress import ACTIONS, progress_scope
from .state_storage import namespace_key, scoped_directory, valid_namespace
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
        or set(row) - {"namespace"} != {"schema", "id", "interface", "action", "pid"}
        or ("namespace" in row and not valid_namespace(row["namespace"]))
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


def _history_root(root: Path, namespace: str | None, *, create=False) -> Path:
    if namespace is None:
        return root
    return scoped_directory(root.parent, namespace, "execution", create=create)


def _visible(row: dict | None, namespace: str | None) -> bool:
    # Historical unbound reservations must remain recoverable, but a bound
    # reservation is visible and actionable only within its exact namespace.
    return row is not None and ("namespace" not in row or row["namespace"] == namespace)


def _public_reservation(row: dict | None) -> dict | None:
    return (
        {k: v for k, v in row.items() if k != "namespace"} if row is not None else None
    )


class ExecutionLease:
    def __init__(
        self,
        root: Path,
        fd: int,
        identifier: str,
        namespace: str | None = None,
        contract_action: str | None = None,
    ):
        self.root, self.fd, self.identifier = root, fd, identifier
        self.namespace = namespace
        self.contract_action = contract_action
        self.progress_failure = False
        self.pid = os.getpid()
        self.closed = False
        self.outcome = "success"
        self.exit_code: int | None = None

    @classmethod
    def acquire(
        cls,
        interface: str,
        action: str,
        *,
        identifier: str | None = None,
        contract_action: str | None = None,
    ):
        identifier = identifier or uuid.uuid4().hex
        if (
            interface not in {"cli", "web"}
            or not _LABEL.fullmatch(action)
            or not _ID.fullmatch(identifier)
            or (contract_action is not None and contract_action not in ACTIONS)
        ):
            raise ValidationError("Invalid execution reservation identity.")
        root = execution_root()
        namespace = namespace_key()
        fd = _lock(root)
        try:
            row = _read(root)
            if row is not None:
                raise ValidationError(
                    "A shared operation requires reconciliation before another live mutation."
                )
            if unresolved_transactions():
                raise ValidationError(
                    "Recover unresolved filesystem transactions before another live mutation."
                )
            for path in root.glob("cancel-*.json"):
                if _ID.fullmatch(path.stem.removeprefix("cancel-")):
                    path.unlink()
            reservation = {
                "schema": _SCHEMA,
                "id": identifier,
                "interface": interface,
                "action": action,
                "pid": os.getpid(),
            }
            if namespace is not None:
                reservation["namespace"] = namespace
            records = _history_root(root, namespace, create=True)
            history.prepare(records, identifier)
            journal._atomic_private(root / "active.json", journal._json(reservation))
            # A failed durable history start retains the recovery marker. No
            # worker is admitted until both records are safely persisted.
            history.begin(records, reservation, contract_action=contract_action)
            return cls(root, fd, identifier, namespace, contract_action)
        except BaseException:
            journal._release_lock(fd)
            raise

    def advance(self, event: str, payload) -> None:
        if self.closed or self.pid != os.getpid() or self.namespace != namespace_key():
            raise ValidationError("Cannot advance an inactive execution contract.")
        persisted = False
        try:
            with defer_signals():
                history.advance(
                    _history_root(self.root, self.namespace),
                    self.identifier,
                    event,
                    payload,
                )
                persisted = True
        finally:
            if not persisted:
                self.progress_failure = True

    def cancellation_requested(self) -> bool:
        path = self.root / f"cancel-{self.identifier}.json"
        try:
            raw = journal._read_private(path)
        except FileNotFoundError:
            return False
        if raw != journal._json({"id": self.identifier, "requested": True}):
            raise ValidationError(
                "Invalid cancellation request; preserve it for inspection."
            )
        return True

    def finish(self, *, uncertain: bool = False, outcome: str | None = None) -> None:
        # The admission descriptor can be transferred to the actual Web
        # worker thread, but a forked child cannot use or close its parent's fd.
        if self.pid != os.getpid() or self.closed:
            raise ValidationError(
                "Execution reservation does not belong to this process."
            )
        try:
            row = _read(self.root)
            if row is None or row["id"] != self.identifier:
                raise ValidationError("Execution reservation identity changed.")
            uncertain = uncertain or self.progress_failure
            status = "recovery-required" if uncertain else outcome or self.outcome
            exit_code = self.exit_code
            if exit_code is None:
                exit_code = {"success": 0, "error": 1, "cancelled": 130}.get(status)
            if row.get("namespace") != self.namespace:
                raise ValidationError("Execution namespace changed.")
            history.finish(
                _history_root(self.root, self.namespace),
                row,
                status,
                exit_code=exit_code,
            )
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
    if lease.closed or lease.pid != os.getpid() or lease.namespace != namespace_key():
        raise ValidationError("Cannot bind an inactive execution reservation.")
    marker = _execution.set((os.getpid(), lease.identifier))
    try:
        from .config_revisions import configuration_revision_scope

        with (
            external_cancellation_scope(lease.cancellation_requested),
            configuration_revision_scope(),
            progress_scope(
                lease.advance if lease.contract_action is not None else None
            ),
        ):
            yield
    finally:
        _execution.reset(marker)


def unresolved_transactions(
    *, identifier: str | None = None, include_running: bool = False
) -> bool:
    try:
        for row in journal.list_transactions(shared=True):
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
        row = _read(root)
        return {
            "status": "running",
            "operation": (
                _public_reservation(row) if _visible(row, namespace_key()) else None
            ),
        }
    try:
        row = _read(root)
        return {
            "status": "recovery-required" if row else "idle",
            "operation": (
                _public_reservation(row) if _visible(row, namespace_key()) else None
            ),
        }
    finally:
        journal._release_lock(fd)


def execution_history(
    *, limit: int = history.MAX_RECORDS, legacy: bool = False
) -> list[dict]:
    # Project a stopped reservation conservatively, even if the terminal history
    # record was written immediately before process death/failed retirement.
    root = execution_root()
    history.validate_limit(limit)
    namespace = None if legacy else namespace_key()
    records = _history_root(root, namespace)
    rows = history.read_history(records)
    if not os.path.lexists(root):
        return rows
    journal._private_directory(root)
    # Observe existing admission state without creating directories or locks.
    try:
        fd = journal._lock(root / "admission.lock")
    except BlockingIOError:
        active = _read(root)
        status = "running"
    except FileNotFoundError:
        active = _read(root)
        status = "recovery-required"
    else:
        try:
            active = _read(root)
            status = "recovery-required"
            # Refresh under the acquired lock: no live writer can retire the
            # reservation or prune history during this snapshot.
            rows = history.read_history(records)
        finally:
            journal._release_lock(fd)
    # Historical active markers are visible to the owner for recovery, but
    # never attach them to a new namespace or expose foreign reservation IDs.
    if active is not None and active.get("namespace") != namespace:
        active = None
    if active is not None and not any(row["id"] == active["id"] for row in rows):
        # The admission marker may predate M09, or persistence may have been
        # interrupted before record creation. Do not invent timestamps.
        rows.insert(
            0,
            {
                "schema": history._SCHEMA,
                "id": active["id"],
                "interface": active["interface"],
                "action": active["action"],
                "started_ns": None,
                "finished_ns": None,
                "reconciled_ns": None,
                "status": "unrecorded",
                "prior_status": None,
            },
        )
    if active is not None:
        rows.sort(key=lambda row: row["id"] != active["id"])
    for row in rows:
        row["recorded_status"] = row["status"]
        if active is not None and active["id"] == row["id"]:
            row["status"] = status
        elif row["status"] == "started":
            row["status"] = "unfinished"
        row["external_effects_verified"] = False
        for source, target in (
            ("started_ns", "started_at"),
            ("finished_ns", "finished_at"),
            ("reconciled_ns", "reconciled_at"),
        ):
            value = row[source]
            row[target] = (
                datetime.fromtimestamp(value / 1e9, tz=timezone.utc).isoformat()
                if value is not None
                else None
            )
    return rows[:limit]


def execution_receipt(identifier: str, *, legacy: bool = False) -> dict:
    if not _ID.fullmatch(identifier):
        raise ValidationError("An exact execution reservation ID is required.")
    row = next(
        (r for r in execution_history(legacy=legacy) if r["id"] == identifier), None
    )
    if row is None:
        raise ValidationError("Operation receipt not found.")
    events = []
    for name, timestamp in (
        ("started", row["started_at"]),
        ("finished", row["finished_at"]),
        ("reconciled", row["reconciled_at"]),
    ):
        if timestamp is not None:
            events.append({"type": name, "at": timestamp})
    receipt = {
        "schema": "dotcli.execution-receipt.v1",
        "id": identifier,
        "plan": {"interface": row["interface"], "action": row["action"]},
        "events": events,
        "result": {
            "status": row["status"],
            "recorded_status": row["recorded_status"],
            "exit_code": row.get("exit_code"),
            "external_effects_verified": False,
        },
    }

    if "contract" in row:
        receipt["contract"] = row["contract"]
    return receipt


def request_execution_cancel(identifier: str) -> dict:
    if not _ID.fullmatch(identifier):
        raise ValidationError("An exact execution reservation ID is required.")
    state = execution_status()
    if (
        state["status"] != "running"
        or not state["operation"]
        or state["operation"]["id"] != identifier
    ):
        raise ValidationError("No live operation matches that ID.")
    root = execution_root()
    journal._private_directory(root)
    journal._atomic_private(
        root / f"cancel-{identifier}.json",
        journal._json({"id": identifier, "requested": True}),
    )
    return {"id": identifier, "status": "cancel-requested", "terminal": False}


def reconcile_execution(identifier: str) -> dict:
    if not _ID.fullmatch(identifier):
        raise ValidationError("An exact execution reservation ID is required.")
    root = execution_root()
    with defer_signals():
        fd = _lock(root)
    try:
        checkpoint()
        row = _read(root)
        if not _visible(row, namespace_key()) or row["id"] != identifier:
            raise ValidationError("No stopped execution reservation matches that ID.")
        if unresolved_transactions(include_running=True):
            raise ValidationError(
                "Recover unresolved filesystem transactions before acknowledging execution reconciliation."
            )
        with cleanup_scope():
            history.reconcile(
                _history_root(root, row.get("namespace"), create=True), row
            )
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
def coordinated_execution(
    interface: str, action: str, *, contract_action: str | None = None
):
    with (
        ensure_cancellation_scope(),
        _coordinated_execution(
            interface, action, contract_action=contract_action
        ) as lease,
    ):
        yield lease


@contextmanager
def _coordinated_execution(
    interface: str, action: str, *, contract_action: str | None = None
):
    with defer_signals():
        lease = ExecutionLease.acquire(
            interface, action, contract_action=contract_action
        )
    uncertain = True
    try:
        with execution_scope(lease):
            checkpoint()
            yield lease
    except OperationCancelled as exc:
        lease.outcome = "cancelled"
        lease.exit_code = 130
        uncertain = (
            lease.progress_failure
            or batch_reconciliation_required()
            or exc.recovery_required
            or unresolved_transactions(identifier=lease.identifier)
        )
        if uncertain and not exc.recovery_required:
            raise OperationCancelled(
                recovery_required=True, completed=exc.completed
            ) from exc
        raise
    except Exception as exc:
        lease.outcome = "error"
        from .errors import translate_legacy_error
        from .exit_codes import map_exception_to_exit_code

        lease.exit_code = map_exception_to_exit_code(translate_legacy_error(exc))
        # Failed rollback must retain the admission marker even if a lower
        # layer replaced the original cancellation exception.
        uncertain = (
            lease.progress_failure
            or batch_reconciliation_required()
            or supervision_failure() is not None
            or isinstance(exc, SupervisionError)
            and exc.recovery_required
            or unresolved_transactions(identifier=lease.identifier)
        )
        raise
    except (KeyboardInterrupt, EOFError):
        lease.exit_code = 130
        raise
    except SystemExit as exc:
        lease.exit_code = (
            exc.code if type(exc.code) is int and 0 <= exc.code <= 255 else 1
        )
        raise
    else:
        failure = supervision_failure()
        uncertain = (
            lease.progress_failure
            or failure is not None
            or unresolved_transactions(identifier=lease.identifier)
        )
        if failure is not None:
            lease.outcome = "error"
            lease.exit_code = 1
            raise failure
        if uncertain:
            lease.outcome = "error"
            lease.exit_code = 1
            raise ValidationError(
                "Execution progress could not be persisted; recovery required."
                if lease.progress_failure
                else "Execution finished with unresolved filesystem transactions; recovery required."
            )
        if batch_reconciliation_required():
            uncertain = True
            lease.outcome = "error"
            if lease.exit_code in (None, 0):
                lease.exit_code = 5
                raise ValidationError(
                    "Synchronization effects are uncertain; reconciliation required."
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
    if (
        command == "env"
        and sub == "secrets"
        and args.secret_storage_command in {"status", "verify"}
    ):
        return "inspection"
    if command == "config" and sub in {"schema", "validate", "effective", "desired"}:
        return "inspection"
    if command == "reconcile" and not getattr(args, "yes", False):
        return "inspection"
    if command is None or command in {"execution", "plan", "diff", "verify"}:
        return "inspection"
    if command == "git" and sub in {"status", "recovery"}:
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
