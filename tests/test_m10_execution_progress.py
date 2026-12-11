"""Durable work-unit plans use the same vocabulary for real CLI/Web operations."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from dotcli import git, operation_history, rsync
from dotcli.execution_coordinator import (
    coordinated_execution,
    execution_receipt,
    execution_status,
    reconcile_execution,
)
from dotcli.execution_progress import cli_contract_action, declare_plan, execute_unit
from dotcli.web import state
from dotcli.web.operations_stream import OperationStreamManager
from tests.test_ov09_web_backend_operation_model import _success_state


@pytest.mark.parametrize("ok", [True, False])
def test_git_local_cli_web_contract_parity(tmp_path, monkeypatch, ok):
    monkeypatch.setattr(git, "git_push", lambda **kwargs: ok)
    monkeypatch.setattr(
        state, "load_operations_state", lambda **kwargs: _success_state("git push")
    )
    monkeypatch.setattr(
        "dotcli.web.operations_stream.OPERATIONS_HISTORY_PATH", tmp_path / "web.json"
    )
    args = SimpleNamespace(
        command="git", git_command="push", dry_run=False, verbose=False
    )
    with coordinated_execution(
        "cli", "git", contract_action=cli_contract_action(args)
    ) as lease:
        result = git.git_push_main(args)
        lease.exit_code = result.exit_code
        lease.outcome = "success" if result.ok else "error"
        cli_id = lease.identifier
    job = OperationStreamManager().start_job(
        action="git-push",
        scope="local",
        dry_run=False,
        selected_hosts=[],
        runner=lambda emit: state.run_operation_action_with_stream(
            "git-push", dry_run=False, emit=emit
        ),
        inline=True,
    )
    cli, web = execution_receipt(cli_id), execution_receipt(job.job_id)
    assert cli["contract"] == web["contract"]
    assert cli["result"] == web["result"]
    assert cli["result"]["exit_code"] == (0 if ok else 5)
    assert cli["contract"]["stages"] == [
        {
            "kind": "local",
            "planned": 1,
            "started": 1,
            "succeeded": int(ok),
            "failed": int(not ok),
            "interrupted": 0,
        }
    ]
    assert [e["type"] for e in cli["contract"]["events"]] == [
        "planned",
        "started",
        "succeeded" if ok else "failed",
    ]


def test_rsync_remote_plan_does_not_publish_hosts_or_arguments(monkeypatch):
    monkeypatch.setattr(rsync, "get_hosts", lambda: ["private-host"])
    monkeypatch.setattr(
        rsync,
        "_load_hosts_config",
        lambda: {"private-host": {"ssh_host": "private-host"}},
    )
    monkeypatch.setattr(rsync, "is_termux_related_host", lambda host: True)
    monkeypatch.setattr(
        rsync,
        "rsync_exec_result",
        lambda *args, **kw: SimpleNamespace(ok=True, diagnostics=None),
    )
    args = SimpleNamespace(
        command="rsync",
        rsync_command="exec",
        host="private-host",
        all=False,
        dry_run=False,
        verbose=False,
        remote_command="private-credential",
    )
    with coordinated_execution(
        "cli", "rsync", contract_action=cli_contract_action(args)
    ) as lease:
        assert rsync.rsync_exec_main(args).ok
        receipt = execution_receipt(lease.identifier)
        assert receipt["contract"]["stages"][0]["succeeded"] == 1
        assert receipt["result"]["status"] == "running"
    encoded = json.dumps(execution_receipt(lease.identifier))
    assert "private-host" not in encoded and "private-credential" not in encoded


def test_interrupted_and_unattempted_units_are_distinct():
    def fail():
        raise RuntimeError("private-credential")

    with (
        pytest.raises(RuntimeError),
        coordinated_execution("cli", "git", contract_action="git-push") as lease,
    ):
        declare_plan(("local", 1), ("remote", 2))
        execute_unit("local", fail)
    receipt = execution_receipt(lease.identifier)
    assert receipt["contract"]["stages"][0]["interrupted"] == 1
    assert receipt["contract"]["stages"][1]["started"] == 0
    assert "private-credential" not in json.dumps(receipt)


def test_bounded_progress_retains_counts():
    with coordinated_execution("cli", "rsync", contract_action="rsync-sync") as lease:
        declare_plan(("remote", 20))
        for _ in range(20):
            execute_unit("remote", lambda: True)
    contract = execution_receipt(lease.identifier)["contract"]
    assert contract["stages"][0]["succeeded"] == 20
    assert contract["sequence"] == 41 and len(contract["events"]) == 12
    assert contract["events"][0]["sequence"] == 30


def test_progress_persistence_failure_requires_reconciliation(monkeypatch):
    original = operation_history.advance

    def fail(root, identifier, event, payload):
        if event == "succeeded":
            raise OSError("injected progress write failure")
        original(root, identifier, event, payload)

    monkeypatch.setattr(operation_history, "advance", fail)
    with (
        pytest.raises(OSError),
        coordinated_execution("cli", "git", contract_action="git-pull") as lease,
    ):
        declare_plan(("local", 1))
        execute_unit("local", lambda: True)
    assert execution_status()["status"] == "recovery-required"
    row = execution_receipt(lease.identifier)
    assert row["contract"]["stages"][0]["started"] == 1
    assert row["contract"]["stages"][0]["succeeded"] == 0
    reconcile_execution(lease.identifier)


@pytest.mark.parametrize("ok", [True, False])
def test_rsync_cli_web_shared_progress(tmp_path, monkeypatch, ok):
    monkeypatch.setattr(rsync, "get_hosts", lambda: ["private-host"])
    monkeypatch.setattr(
        rsync,
        "_load_hosts_config",
        lambda: {"private-host": {"ssh_host": "private-host"}},
    )
    monkeypatch.setattr(
        rsync,
        "rsync_sync_result",
        lambda *args, **kw: SimpleNamespace(ok=ok, diagnostics=None),
    )
    monkeypatch.setattr(
        state,
        "load_operations_state",
        lambda **kwargs: _success_state("rsync sync", "private-host"),
    )
    monkeypatch.setattr(
        "dotcli.web.operations_stream.OPERATIONS_HISTORY_PATH", tmp_path / "web.json"
    )
    args = SimpleNamespace(
        command="rsync",
        rsync_command="sync",
        host="private-host",
        all=False,
        dry_run=False,
        verbose=False,
    )
    with coordinated_execution(
        "cli", "rsync", contract_action=cli_contract_action(args)
    ) as lease:
        result = rsync.rsync_sync_main(args)
        lease.exit_code = result.exit_code
        lease.outcome = "success" if result.ok else "error"
        cli_id = lease.identifier
    job = OperationStreamManager().start_job(
        action="rsync-sync",
        scope="private-host",
        dry_run=False,
        selected_hosts=["private-host"],
        runner=lambda emit: state.run_operation_action_with_stream(
            "rsync-sync", hosts=["private-host"], dry_run=False, emit=emit
        ),
        inline=True,
    )
    cli, web = execution_receipt(cli_id), execution_receipt(job.job_id)
    assert cli["contract"] == web["contract"]
    assert cli["result"] == web["result"]
    assert "private-host" not in json.dumps(web)


def test_actual_cli_entrypoint_records_action(monkeypatch):
    import sys

    from dotcli.__main__ import main
    from dotcli.execution_coordinator import execution_history
    from dotcli.runtime_context import RuntimeContext, runtime_scope

    monkeypatch.setattr(git, "git_push", lambda **kwargs: True)
    monkeypatch.setattr(sys, "argv", ["dotcli", "git", "push"])
    context = RuntimeContext.capture()
    assert main(context=context) == 0
    with runtime_scope(context):
        row = execution_history()[0]
        assert row["contract"]["action"] == "git-push"
        assert row["contract"]["stages"][0]["succeeded"] == 1
