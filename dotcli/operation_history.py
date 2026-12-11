"""Bounded, private metadata for shared live executions.

Writers hold the execution admission lock. Each record is atomically replaced;
readers never mutate the store. This is not a rollback or remote-success receipt.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import time
from pathlib import Path

from . import transaction_journal as journal
from .errors import ValidationError
from .execution_progress import initial_contract, transition, valid_contract

_SCHEMA = "dotcli.operation-history.v1"
_ID = re.compile(r"[a-f0-9]{32}\Z")
_LABEL = re.compile(r"[a-z][a-z0-9 -]{0,63}\Z")
_STATUSES = {
    "started",
    "success",
    "error",
    "cancelled",
    "recovery-required",
    "reconciled",
}
_RETAINABLE = {"success", "error", "cancelled", "reconciled"}
MAX_RECORDS = 100
MAX_RECORD_BYTES = 4096


def _directory(root: Path, *, create: bool = False) -> Path:
    journal._private_directory(root)
    directory = root / "history"
    journal._private_directory(directory, create=create)
    return directory


def _timestamp(value) -> bool:
    # Bounded nanosecond Unix time; corrupt records cannot crash projections.
    return type(value) is int and 0 < value < 2**63


def _valid(row: dict, identifier: str) -> bool:
    return (
        isinstance(row, dict)
        and set(row) - {"exit_code", "contract"}
        == {
            "schema",
            "id",
            "interface",
            "action",
            "started_ns",
            "finished_ns",
            "status",
            "reconciled_ns",
            "prior_status",
        }
        and row["schema"] == _SCHEMA
        and (
            "contract" not in row
            or valid_contract(row["contract"])
            and row.get("action")
            in {row["contract"]["action"], row["contract"]["action"].split("-", 1)[0]}
        )
        and (
            "exit_code" not in row
            or row["exit_code"] is None
            or (type(row["exit_code"]) is int and 0 <= row["exit_code"] <= 255)
        )
        and row["id"] == identifier
        and _ID.fullmatch(identifier) is not None
        and row["interface"] in ("cli", "web")
        and isinstance(row["action"], str)
        and _LABEL.fullmatch(row["action"]) is not None
        and row["status"] in _STATUSES
        and (
            _timestamp(row["started_ns"])
            or row["status"] == "reconciled"
            and row["started_ns"] is None
        )
        and (
            row["finished_ns"] is None
            if row["status"] == "started"
            else _timestamp(row["finished_ns"])
            or row["status"] == "reconciled"
            and row["finished_ns"] is None
        )
        and (
            _timestamp(row["reconciled_ns"])
            and row["prior_status"] in (_STATUSES - {"reconciled"}) | {"unrecorded"}
            if row["status"] == "reconciled"
            else row["reconciled_ns"] is None and row["prior_status"] is None
        )
    )


def _read(path: Path) -> dict:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.geteuid()
            or info.st_nlink != 1
            or stat.S_IMODE(info.st_mode) & 0o077
            or info.st_size > MAX_RECORD_BYTES
        ):
            raise ValidationError("Unsafe operation history record.")
        data = stream.read(MAX_RECORD_BYTES + 1)
    try:
        if len(data) > MAX_RECORD_BYTES:
            raise ValueError("oversize")
        envelope = json.loads(data)
        row = envelope["record"]
        if (
            set(envelope) != {"record", "sha256"}
            or not _valid(row, path.stem)
            or envelope["sha256"] != hashlib.sha256(journal._json(row)).hexdigest()
        ):
            raise ValueError("invalid record")
    except (ValueError, TypeError, KeyError) as exc:
        raise ValidationError(
            "Invalid operation history record; preserve it for inspection."
        ) from exc
    return row


def _write(directory: Path, row: dict) -> None:
    if not _valid(row, row["id"]):
        raise ValidationError("Invalid operation history transition.")
    journal._atomic_private(
        directory / (row["id"] + ".json"),
        journal._json(
            {"record": row, "sha256": hashlib.sha256(journal._json(row)).hexdigest()}
        ),
    )


def _rows(directory: Path) -> list[dict]:
    rows = []
    for path in directory.iterdir():
        if path.suffix != ".json" or not _ID.fullmatch(path.stem):
            continue
        try:
            rows.append(_read(path))
        except FileNotFoundError:
            # A reader may race bounded retention, but not an in-place write.
            continue
        if len(rows) > MAX_RECORDS:
            raise ValidationError("Operation history exceeds its retention bound.")
    return sorted(
        rows,
        key=lambda row: (row["started_ns"] or row["reconciled_ns"] or 0, row["id"]),
        reverse=True,
    )


def _new(reservation: dict) -> dict:
    return {
        "schema": _SCHEMA,
        "id": reservation["id"],
        "interface": reservation["interface"],
        "action": reservation["action"],
        "started_ns": time.time_ns(),
        "finished_ns": None,
        "status": "started",
        "reconciled_ns": None,
        "prior_status": None,
        "exit_code": None,
    }


def prepare(root: Path, identifier: str) -> None:
    """Reject corrupt/full/duplicate stores before publishing an active marker."""
    directory = _directory(root, create=True)
    if os.path.lexists(directory / (identifier + ".json")):
        raise ValidationError("Operation history identity already exists.")
    rows = _rows(directory)
    if len(rows) >= MAX_RECORDS and not any(
        row["status"] in _RETAINABLE for row in rows
    ):
        raise ValidationError("Operation history is full of unresolved records.")


def _allocate(directory: Path) -> None:
    rows = _rows(directory)
    if len(rows) >= MAX_RECORDS:
        victim = next(
            (row for row in reversed(rows) if row["status"] in _RETAINABLE), None
        )
        if victim is None:
            raise ValidationError("Operation history is full of unresolved records.")
        (directory / (victim["id"] + ".json")).unlink()
        journal._sync_dir(directory)


def begin(root: Path, reservation: dict, *, contract_action: str | None = None) -> None:
    prepare(root, reservation["id"])
    directory = _directory(root)
    _allocate(directory)
    row = _new(reservation)
    if contract_action is not None:
        row["contract"] = initial_contract(contract_action)
    _write(directory, row)


def advance(root: Path, identifier: str, event: str, payload) -> None:
    directory = _directory(root)
    row = _read(directory / (identifier + ".json"))
    if row["status"] != "started" or "contract" not in row:
        raise ValidationError("Execution progress requires a live contract.")
    transition(row["contract"], event, payload)
    _write(directory, row)


def finish(
    root: Path, reservation: dict, status: str, *, exit_code: int | None = None
) -> None:
    directory = _directory(root)
    row = _read(directory / (reservation["id"] + ".json"))
    if (
        row["status"] != "started"
        or row["interface"] != reservation["interface"]
        or row["action"] != reservation["action"]
        or status not in {"success", "error", "cancelled", "recovery-required"}
    ):
        raise ValidationError("Operation history identity or transition mismatch.")
    row.update(status=status, finished_ns=time.time_ns(), exit_code=exit_code)
    _write(directory, row)


def reconcile(root: Path, reservation: dict) -> None:
    directory = _directory(root, create=True)
    path = directory / (reservation["id"] + ".json")
    try:
        row = _read(path)
    except FileNotFoundError:
        # Pre-M09 reservation, or admission interrupted before record creation.
        _allocate(directory)
        row = _new(reservation)
        # The old start and finish times are unknown; do not invent them.
        row.update(
            started_ns=None,
            status="reconciled",
            reconciled_ns=time.time_ns(),
            prior_status="unrecorded",
        )
        _write(directory, row)
        return
    if (
        row["interface"] != reservation["interface"]
        or row["action"] != reservation["action"]
    ):
        raise ValidationError(
            "Operation history identity mismatch during reconciliation."
        )
    if row["status"] != "reconciled":
        now = time.time_ns()
        row.update(
            status="reconciled",
            prior_status=row["status"],
            reconciled_ns=now,
        )
        _write(directory, row)


def validate_limit(limit: int) -> None:
    if type(limit) is not int or not 1 <= limit <= MAX_RECORDS:
        raise ValidationError(f"History limit must be between 1 and {MAX_RECORDS}.")


def read_history(root: Path, *, limit: int | None = None) -> list[dict]:
    limit = MAX_RECORDS if limit is None else limit
    validate_limit(limit)
    if not os.path.lexists(root) or not os.path.lexists(root / "history"):
        return []
    return _rows(_directory(root))[:limit]
