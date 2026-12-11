"""Persistent shared operation metadata, not external-effect verification."""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from dotcli import operation_history as history
from dotcli import transaction_journal as journal
from dotcli.errors import ValidationError
from dotcli.execution_coordinator import (
    ExecutionLease,
    coordinated_execution,
    execution_history,
    execution_root,
    execution_status,
    reconcile_execution,
)
from dotcli.web.operations_stream import OperationStreamManager
from tests.test_m06_cancellation_correctness import wait_for
from tests.test_ov09_web_backend_operation_model import _success_state


def test_read_only_empty_history():
    assert execution_history() == []
    assert not execution_root().exists()
    with pytest.raises(ValidationError):
        execution_history(limit=0)


def test_terminal_history_and_privacy():
    with coordinated_execution("cli", "git") as lease:
        identifier = lease.identifier
        assert execution_history()[0]["status"] == "running"
    row = execution_history()[0]
    assert row["id"] == identifier and row["status"] == "success"
    assert row["external_effects_verified"] is False
    file = execution_root() / "history" / f"{identifier}.json"
    assert file.stat().st_mode & 0o777 == 0o600
    assert file.parent.stat().st_mode & 0o777 == 0o700
    assert set(json.loads(file.read_bytes())["record"]) == {
        "schema",
        "id",
        "interface",
        "action",
        "started_ns",
        "finished_ns",
        "status",
        "reconciled_ns",
        "prior_status",
        "exit_code",
    }


def test_exception_and_nonzero_outcomes():
    with (
        pytest.raises(RuntimeError, match="private secret"),
        coordinated_execution("cli", "apply"),
    ):
        raise RuntimeError("private secret")
    with coordinated_execution("cli", "git") as lease:
        lease.outcome = "error"
    rows = execution_history()
    assert [r["status"] for r in rows] == ["error", "error"]
    assert "private secret" not in json.dumps(rows)


def test_web_worker_shares_history(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "dotcli.web.operations_stream.OPERATIONS_HISTORY_PATH", tmp_path / "web.json"
    )
    manager = OperationStreamManager()
    job = manager.start_job(
        action="git-push",
        scope="local",
        dry_run=False,
        selected_hosts=["private-host"],
        runner=lambda emit: _success_state(),
        inline=True,
    )
    row = execution_history()[0]
    assert (
        row["id"] == job.job_id
        and row["interface"] == "web"
        and row["status"] == "success"
    )
    assert "private-host" not in json.dumps(row)
    manager.start_job(
        action="git-push",
        scope="local",
        dry_run=True,
        selected_hosts=[],
        runner=lambda emit: _success_state(),
        inline=True,
    )
    assert len(execution_history()) == 1


def test_sigkill_history_and_reconciliation(crash_environment):
    work, env, _ = crash_environment
    ready = work / "history-ready"
    code = """from dotcli.execution_coordinator import coordinated_execution
from pathlib import Path
import time,sys
with coordinated_execution('cli','git') as lease:
    Path(sys.argv[1]).write_text(lease.identifier)
    while True: time.sleep(.05)
"""
    child = subprocess.Popen([sys.executable, "-c", code, str(ready)], env=env)
    try:
        wait_for(ready.exists)
        identifier = ready.read_text()
        assert execution_history()[0]["status"] == "running"
    finally:
        child.kill()
        child.wait(timeout=10)
    row = execution_history()[0]
    assert row["id"] == identifier and row["status"] == "recovery-required"
    assert row["recorded_status"] == "started"
    result = reconcile_execution(identifier)
    assert result["external_effects_verified"] is False
    row = execution_history()[0]
    assert row["status"] == "reconciled" and row["reconciled_ns"]
    assert row["prior_status"] == "started" and row["finished_ns"] is None
    assert execution_status()["status"] == "idle"


def test_retention_preserves_unresolved(monkeypatch):
    monkeypatch.setattr(history, "MAX_RECORDS", 3)
    with coordinated_execution("cli", "git") as lease:
        oldest = lease.identifier
    with coordinated_execution("cli", "apply"):
        pass
    with coordinated_execution("web", "git-push"):
        pass
    lease = ExecutionLease.acquire("cli", "rsync")
    try:
        rows = history.read_history(execution_root(), limit=3)
        assert len(rows) == 3 and oldest not in {row["id"] for row in rows}
    finally:
        lease.finish(uncertain=True)
    with pytest.raises(ValidationError, match="requires reconciliation"):
        ExecutionLease.acquire("cli", "git")
    assert history.read_history(execution_root(), limit=3)[0]["id"] == lease.identifier


def test_failed_terminal_write_keeps_reservation(monkeypatch):
    lease = ExecutionLease.acquire("cli", "git")
    with monkeypatch.context() as context:

        def fail(*args, **kwargs):
            raise OSError("injected terminal storage failure")

        context.setattr(history, "_write", fail)
        with pytest.raises(OSError):
            lease.finish()
    assert execution_history()[0]["status"] == "recovery-required"
    reconcile_execution(lease.identifier)
    assert execution_history()[0]["status"] == "reconciled"


def test_corrupt_history_fails_closed(tmp_path):
    with coordinated_execution("cli", "git") as lease:
        pass
    file = execution_root() / "history" / f"{lease.identifier}.json"
    file.write_text("{}")
    with pytest.raises(ValidationError, match="Invalid operation history"):
        execution_history()
    assert file.read_text() == "{}"
    target = tmp_path / "secret"
    target.write_text("never-read")
    file.unlink()
    file.symlink_to(target)
    with pytest.raises(OSError):
        execution_history()
    assert target.read_text() == "never-read"


def test_legacy_reservation_reconciles_without_inventing_success():
    root = execution_root()
    journal._private_directory(root, create=True)
    identifier = "a" * 32
    journal._atomic_private(
        root / "active.json",
        journal._json(
            {
                "schema": "dotcli.execution-reservation.v1",
                "id": identifier,
                "interface": "cli",
                "action": "git",
                "pid": os.getpid(),
            }
        ),
    )
    before = execution_history()[0]
    assert (
        before["recorded_status"] == "unrecorded"
        and before["status"] == "recovery-required"
    )
    assert not (root / "admission.lock").exists()
    reconcile_execution(identifier)
    row = execution_history()[0]
    assert row["status"] == "reconciled" and row["prior_status"] == "unrecorded"
    assert row["started_ns"] is None and row["finished_ns"] is None


def test_cli_history_visible_in_new_process(crash_environment):
    _, env, _ = crash_environment
    with coordinated_execution("web", "git-push") as lease:
        pass
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "dotcli",
            "execution",
            "history",
            "--limit",
            "1",
            "--legacy",
        ],
        env={**env, "FORCE_COLOR": "1"},
        text=True,
        capture_output=True,
        timeout=20,
        check=True,
    )
    assert json.loads(result.stdout)[0]["id"] == lease.identifier


def test_duplicate_and_corrupt_preflight_do_not_create_active_marker():
    with coordinated_execution("cli", "git") as lease:
        pass
    with pytest.raises(ValidationError, match="identity already exists"):
        ExecutionLease.acquire("cli", "git", identifier=lease.identifier)
    assert execution_status()["status"] == "idle"
    path = execution_root() / "history" / f"{lease.identifier}.json"
    path.write_text("{}")
    with pytest.raises(ValidationError, match="Invalid operation history"):
        ExecutionLease.acquire("web", "git-push")
    assert execution_status()["status"] == "idle"


def test_history_admission_failure_records_no_worker(monkeypatch):
    with monkeypatch.context() as context:

        def fail(*args, **kwargs):
            raise OSError("injected admission failure")

        context.setattr(history, "_write", fail)
        with pytest.raises(OSError):
            ExecutionLease.acquire("cli", "git")
    status = execution_status()
    assert status["status"] == "recovery-required"
    assert execution_history()[0]["recorded_status"] == "unrecorded"
    reconcile_execution(status["operation"]["id"])
    assert execution_status()["status"] == "idle"


def test_history_web_view_reports_live_cli_without_raw_payload(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from dotcli.web.app import create_app

    monkeypatch.setattr(
        "dotcli.web.operations_stream.OPERATIONS_HISTORY_PATH", tmp_path / "web.json"
    )
    with coordinated_execution("cli", "git") as lease:
        pass
    response = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    ).get("/operations")
    assert response.status_code == 200
    assert "Shared live operation history" in response.text
    assert lease.identifier in response.text


def test_terminal_record_before_failed_retirement_is_not_reported_success(monkeypatch):
    from dotcli import execution_coordinator as coordinator

    lease = ExecutionLease.acquire("cli", "git")
    with monkeypatch.context() as context:

        def fail(*args, **kwargs):
            raise OSError("injected retirement failure")

        context.setattr(coordinator, "_clear", fail)
        with pytest.raises(OSError):
            lease.finish()
    row = execution_history()[0]
    assert row["status"] == "recovery-required" and row["recorded_status"] == "success"
    finished = row["finished_ns"]
    reconcile_execution(lease.identifier)
    row = execution_history()[0]
    assert row["status"] == "reconciled" and row["prior_status"] == "success"
    assert row["finished_ns"] == finished and not row["external_effects_verified"]
