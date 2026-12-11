"""M17: isolated owned state with shared admission and legacy recovery."""

import json
import subprocess
import sys
from dataclasses import replace

import pytest

from dotcli import paths
from dotcli import transaction_journal as journal
from dotcli.asset_transactions import recover_transaction
from dotcli.errors import ValidationError
from dotcli.execution_coordinator import (
    ExecutionLease,
    coordinated_execution,
    execution_history,
    execution_receipt,
    execution_status,
    reconcile_execution,
    request_execution_cancel,
)
from dotcli.runtime_context import RuntimeContext, runtime_scope
from dotcli.state_storage import context_directory, namespace_key
from dotcli.web.operations_stream import OperationStreamManager
from tests.test_ov09_web_backend_operation_model import _success_state


@pytest.fixture(autouse=True)
def isolated_transaction_journals():
    # Exercise the actual XDG/context path resolver rather than the general
    # suite fixture that replaces journal_root with a fixed test path.
    pass


@pytest.fixture
def contexts(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    a, b = (
        RuntimeContext.capture(
            {"HOME": str(home), "DOTCLI_REPO_ROOT": str(tmp_path / name)}
        )
        for name in ("alpha", "beta")
    )
    for ctx in a, b:
        (ctx.dotfiles / "bin").mkdir(parents=True)
    return a, b


def test_identity_and_read_only_discovery(contexts):
    a, b = contexts
    assert namespace_key(a) != namespace_key(b)
    assert namespace_key(a) == namespace_key(replace(a, hostname="other"))
    assert namespace_key(a) != namespace_key(replace(a, config_filename="other.yaml"))
    assert namespace_key(a) != namespace_key(replace(a, home=a.home / "other"))
    with runtime_scope(a):
        assert execution_history() == []
        assert paths.state_file() == context_directory(a, "builder") / "state.json"
        with pytest.raises(ValueError, match="active runtime"):
            paths.state_file(b.dotfiles)
        OperationStreamManager(runtime=a)
    assert not a.state.exists()


def test_shared_admission_foreign_visibility_and_cancel(contexts):
    a, b = contexts
    with runtime_scope(a):
        lease = ExecutionLease.acquire("cli", "git")
        assert execution_receipt(lease.identifier)["result"]["status"] == "running"
    try:
        with runtime_scope(b):
            assert execution_status() == {"status": "running", "operation": None}
            assert execution_history() == []
            with pytest.raises(ValidationError, match="No live"):
                request_execution_cancel(lease.identifier)
            with pytest.raises(ValidationError, match="Another live"):
                ExecutionLease.acquire("web", "apply")
        with runtime_scope(a):
            assert (
                request_execution_cancel(lease.identifier)["status"]
                == "cancel-requested"
            )
            assert lease.cancellation_requested()
    finally:
        with runtime_scope(a):
            lease.finish(outcome="cancelled")
    with runtime_scope(b), coordinated_execution("web", "apply") as other:
        assert execution_history()[0]["id"] == other.identifier
    with runtime_scope(a):
        assert [row["id"] for row in execution_history()] == [lease.identifier]
        assert not execution_history(legacy=True)
    for ctx in a, b:
        directory = context_directory(ctx, "execution") / "history"
        assert directory.stat().st_mode & 0o777 == 0o700
        assert all(p.stat().st_mode & 0o777 == 0o600 for p in directory.iterdir())


def test_stopped_foreign_reservation_blocks_without_disclosing(contexts):
    a, b = contexts
    with runtime_scope(a):
        lease = ExecutionLease.acquire("cli", "apply")
        lease.finish(uncertain=True)
    with runtime_scope(b):
        assert execution_status() == {"status": "recovery-required", "operation": None}
        with pytest.raises(ValidationError, match="No stopped"):
            reconcile_execution(lease.identifier)
        with pytest.raises(ValidationError, match="requires reconciliation"):
            ExecutionLease.acquire("cli", "apply")
    with runtime_scope(a):
        assert reconcile_execution(lease.identifier)["status"] == "reconciled"
        assert execution_history()[0]["status"] == "reconciled"


def test_legacy_records_are_preserved_and_explicitly_readable(contexts, monkeypatch):
    a, b = contexts
    monkeypatch.setenv("XDG_STATE_HOME", str(a.state.parent))
    with coordinated_execution("cli", "git") as lease:
        identifier = lease.identifier
    original = a.state / "execution/history" / (identifier + ".json")
    data = original.read_bytes()
    stopped = ExecutionLease.acquire("cli", "apply")
    stopped.finish(uncertain=True)
    with runtime_scope(a):
        assert execution_history() == []
        assert any(row["id"] == identifier for row in execution_history(legacy=True))
        assert reconcile_execution(stopped.identifier)["status"] == "reconciled"
    with runtime_scope(b):
        assert execution_history() == []
    assert original.read_bytes() == data


def test_web_histories_isolate_same_home_and_preserve_legacy(contexts):
    a, b = contexts
    legacy = a.home / ".config/dotcli/web/operations-history.json"
    legacy.parent.mkdir(parents=True)
    legacy.write_text('{"jobs": []}')
    for ctx in a, b:
        with runtime_scope(ctx):
            manager = OperationStreamManager(runtime=ctx)
            job = manager.start_job(
                action="git-status",
                scope="local",
                dry_run=True,
                selected_hosts=[],
                runner=lambda emit: _success_state(),
                inline=True,
            )
            payload = json.loads(
                (context_directory(ctx, "web") / legacy.name).read_text()
            )
            assert {row["job_id"] for row in payload["jobs"]} == {job.job_id}
    assert legacy.read_text() == '{"jobs": []}'
    assert (context_directory(a, "web") / legacy.name).read_bytes() != (
        context_directory(b, "web") / legacy.name
    ).read_bytes()


def test_foreign_journal_is_hidden_but_globally_blocks(contexts):
    a, b = contexts
    with runtime_scope(a):
        opened = journal.TransactionJournal.create()
        identifier = opened.directory.name
        opened.close(cleanup=False)
        assert journal.list_transactions()[0]["id"] == identifier
    with runtime_scope(b):
        assert journal.list_transactions() == []
        assert journal.list_transactions(shared=True)[0]["id"] == identifier
        with pytest.raises(PermissionError, match="different runtime namespace"):
            recover_transaction(identifier)
        with pytest.raises(ValidationError, match="Recover unresolved"):
            ExecutionLease.acquire("cli", "apply")
    with runtime_scope(a):
        assert recover_transaction(identifier)["phase"] == "rolled-back"


def test_unsafe_namespace_ancestor_refused(contexts, tmp_path):
    a, _ = contexts
    a.state.mkdir(parents=True, mode=0o700)
    outside = tmp_path / "outside"
    outside.mkdir(mode=0o700)
    (a.state / "namespaces").symlink_to(outside, target_is_directory=True)
    with runtime_scope(a):
        with pytest.raises(PermissionError):
            execution_history()
        with pytest.raises(PermissionError):
            paths.state_file()
        with pytest.raises(PermissionError):
            OperationStreamManager(runtime=a)
    assert not list(outside.iterdir())


def test_cli_new_process_shares_exact_namespace(contexts):
    from dotcli.runtime_context import runtime_child_environment

    a, b = contexts
    with runtime_scope(a), coordinated_execution("web", "git-push") as lease:
        identifier = lease.identifier
        env_a = runtime_child_environment()
    with runtime_scope(b):
        env_b = runtime_child_environment()
    argv = [sys.executable, "-m", "dotcli", "execution", "history", "--limit", "1"]
    for env, expected in ((env_a, [identifier]), (env_b, [])):
        result = subprocess.run(
            argv, env=env, text=True, capture_output=True, timeout=20, check=True
        )
        assert [row["id"] for row in json.loads(result.stdout)] == expected


def test_builder_cache_and_foreign_store_mutation_guard(contexts):
    from dotcli.asset_transactions import FilesystemTransaction
    from dotcli.builder import _save_builder_state

    a, b = contexts
    for ctx, value in ((a, "alpha"), (b, "beta")):
        with runtime_scope(ctx):
            context_directory(ctx, "builder", create=True)
            _save_builder_state(paths.state_file(), {"fixture": value})
    with runtime_scope(a):
        assert json.loads(paths.state_file().read_text()) == {"fixture": "alpha"}
        foreign = context_directory(b, "builder") / "state.json"
        with (
            pytest.raises(ValueError, match="foreign or protected"),
            FilesystemTransaction([foreign]),
        ):
            pytest.fail("foreign cache mutation admitted")
        assert json.loads(foreign.read_text()) == {"fixture": "beta"}
    with runtime_scope(b):
        assert json.loads(paths.state_file().read_text()) == {"fixture": "beta"}


def test_unsafe_web_history_preserved(contexts, tmp_path):
    a, _ = contexts
    destination = context_directory(a, "web", create=True) / "operations-history.json"
    outside = tmp_path / "outside.json"
    outside.write_text('{"jobs": []}')
    destination.symlink_to(outside)
    with runtime_scope(a):
        manager = OperationStreamManager(runtime=a)
        assert manager.history_diagnostics
        manager.start_job(
            action="git-status",
            scope="local",
            dry_run=True,
            selected_hosts=[],
            runner=lambda emit: _success_state(),
            inline=True,
        )
    assert destination.is_symlink()
    assert outside.read_text() == '{"jobs": []}'
