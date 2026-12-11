"""Cross-interface admission is durable, exact-ID, and worker-owned."""

from __future__ import annotations

import json
import subprocess
import sys
import threading

import pytest

from dotcli.errors import ValidationError
from dotcli.execution_coordinator import (
    ExecutionLease,
    coordinated_execution,
    execution_root,
    execution_status,
    inspection_scope,
    reconcile_execution,
)
from dotcli.web.operations_stream import OperationStreamManager
from tests.test_m06_cancellation_correctness import wait_for
from tests.test_ov09_web_backend_operation_model import _success_state


def cli(env, *args):
    return subprocess.run(
        [sys.executable, "-m", "dotcli", *args],
        check=False,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def start(manager, runner, *, dry_run=False, inline=False):
    return manager.start_job(
        action="git-push",
        scope="local",
        dry_run=dry_run,
        selected_hosts=["local"],
        runner=runner,
        inline=inline,
    )


@pytest.fixture
def managers(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "dotcli.web.operations_stream.OPERATIONS_HISTORY_PATH",
        tmp_path / "history.json",
    )
    return OperationStreamManager(), OperationStreamManager()


def test_read_only_inspection_does_not_create_admission_state():
    assert execution_status() == {"status": "idle", "operation": None}
    assert not execution_root().exists()


def test_two_managers_cannot_run_concurrent_live_mutations(managers):
    first, other = managers
    entered, release = threading.Event(), threading.Event()

    def runner(emit):
        entered.set()
        assert release.wait(10)
        return _success_state()

    job = start(first, runner)
    try:
        assert entered.wait(10)
        assert execution_status()["operation"]["id"] == job.job_id
        with pytest.raises(ValidationError, match="already running"):
            start(other, lambda emit: pytest.fail("second mutation ran"), inline=True)
        preview = start(other, lambda emit: _success_state(), dry_run=True, inline=True)
        assert preview.status == "success"
        with pytest.raises(ValidationError, match="already running"):
            reconcile_execution(job.job_id)
    finally:
        release.set()
        wait_for(lambda: not job.terminal_pending)
    assert execution_status()["status"] == "idle"
    assert start(other, lambda emit: _success_state(), inline=True).status == "success"


def test_web_worker_excludes_real_cli_process(crash_environment, managers):
    _, env, _ = crash_environment
    first, _ = managers
    entered, release = threading.Event(), threading.Event()

    def runner(emit):
        entered.set()
        # Only the test owner releases this reservation, in the finally block.
        # A slow child must not accidentally unlock the live operation.
        release.wait()
        return _success_state()

    job = start(first, runner)
    try:
        assert entered.wait(8)
        result = cli(env, "host-info")
        assert (
            result.returncode == 2
            and "already running" in result.stdout + result.stderr
        )
        assert execution_status()["operation"]["id"] == job.job_id
        info = cli(env, "execution", "status")
        assert info.returncode == 0 and job.job_id in info.stdout
        assert execution_status()["operation"]["id"] == job.job_id
        assert job.status == "running"
    finally:
        release.set()
        wait_for(lambda: not job.terminal_pending)
    assert execution_status()["status"] == "idle"


def test_admission_and_inspection_do_not_import_unrelated_services(crash_environment):
    _, env, _ = crash_environment
    # Exercise the real module entrypoint with a fresh interpreter. A denied
    # import is a deterministic failure, independent of startup speed.
    code = """import runpy, sys
class RejectUnrelatedServices:
    def find_spec(self, fullname, path=None, target=None):
        blocked = ('dotcli.builder', 'dotcli.bin_manager',
                   'dotcli.completion_manager', 'dotcli.shell_assets',
                   'dotcli.zsh', 'dotcli.git', 'dotcli.rsync', 'dotcli.web')
        if any(fullname == name or fullname.startswith(name + '.') for name in blocked):
            raise AssertionError('unrelated CLI import: ' + fullname)
sys.meta_path.insert(0, RejectUnrelatedServices())
runpy.run_module('dotcli', run_name='__main__', alter_sys=True)
"""

    def guarded(*args):
        return subprocess.run(
            [sys.executable, "-c", code, *args],
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

    with coordinated_execution("web", "git-push") as lease:
        busy = guarded("host-info")
        assert busy.returncode == 2, busy.stderr
        assert "already running" in busy.stdout + busy.stderr
        status = guarded("execution", "status")
        assert status.returncode == 0, status.stderr
        assert json.loads(status.stdout)["operation"]["id"] == lease.identifier
        assert execution_status()["operation"]["id"] == lease.identifier
    status = guarded("execution", "status")
    assert status.returncode == 0, status.stderr
    assert json.loads(status.stdout)["status"] == "idle"


def test_cli_lease_excludes_web_and_recovers_after_sigkill(crash_environment, managers):
    work, env, _ = crash_environment
    first, _ = managers
    ready = work / "ready"
    code = """from dotcli.execution_coordinator import coordinated_execution
from pathlib import Path
import sys,time
with coordinated_execution('cli','git') as lease:
    Path(sys.argv[1]).write_text(lease.identifier)
    while True: time.sleep(.05)
"""
    child = subprocess.Popen([sys.executable, "-c", code, str(ready)], env=env)
    try:
        wait_for(ready.exists)
        identifier = ready.read_text()
        with pytest.raises(ValidationError, match="already running"):
            start(first, lambda emit: pytest.fail("web mutation ran"), inline=True)
    finally:
        child.kill()
        child.wait(timeout=10)
    assert execution_status()["status"] == "recovery-required"
    with pytest.raises(ValidationError, match="requires reconciliation"):
        start(
            first, lambda emit: pytest.fail("stale reservation bypassed"), inline=True
        )
    assert cli(env, "execution", "reconcile", identifier).returncode != 0
    assert cli(env, "execution", "reconcile", "0" * 32, "--yes").returncode == 2
    assert cli(env, "execution", "reconcile", identifier, "--yes").returncode == 0
    assert start(first, lambda emit: _success_state(), inline=True).status == "success"


def test_reconcile_requires_filesystem_rollback(crash_environment):
    work, env, _ = crash_environment
    target = work / "target"
    target.write_text("original")
    code = """import os,sys
from pathlib import Path
from dotcli.execution_coordinator import coordinated_execution
from dotcli.asset_transactions import FilesystemTransaction
from dotcli.config_io import atomic_write_text
p=Path(sys.argv[1])
with coordinated_execution('cli','apply'):
    with FilesystemTransaction([p]):
        atomic_write_text(p, 'changed')
        os._exit(71)
"""
    result = subprocess.run(
        [sys.executable, "-c", code, str(target)], check=False, env=env
    )
    assert result.returncode == 71
    identifier = execution_status()["operation"]["id"]
    from dotcli.transaction_journal import list_transactions

    (row,) = list_transactions()
    with pytest.raises(ValidationError, match="Recover unresolved"):
        reconcile_execution(identifier)
    assert cli(env, "transaction", "recover", row["id"], "--yes").returncode == 0
    assert target.read_text() == "original"
    assert execution_status()["status"] == "recovery-required"
    assert reconcile_execution(identifier)["external_effects_verified"] is False
    assert execution_status()["status"] == "idle"


def test_worker_launch_failure_releases_admission(managers, monkeypatch):
    first, _ = managers

    def fail(self):
        raise RuntimeError("injected thread failure")

    monkeypatch.setattr(threading.Thread, "start", fail)
    with pytest.raises(RuntimeError, match="thread failure"):
        start(first, lambda emit: pytest.fail("worker unexpectedly ran"))
    assert execution_status()["status"] == "idle"


def test_lease_does_not_expose_command_parameters():
    lease = ExecutionLease.acquire("cli", "rsync")
    try:
        row = json.loads((execution_root() / "active.json").read_text())
        assert set(row) == {"id", "schema", "interface", "action", "pid"}
        assert (execution_root() / "active.json").stat().st_mode & 0o077 == 0
        assert execution_root().stat().st_mode & 0o077 == 0
    finally:
        lease.finish()


def test_corrupt_marker_refuses_and_preserves_evidence():
    lease = ExecutionLease.acquire("cli", "apply")
    lease.finish(uncertain=True)
    path = execution_root() / "active.json"
    path.write_text('{"unrecognized": true}')
    original = path.read_bytes()
    with pytest.raises(ValidationError, match="Invalid execution reservation"):
        ExecutionLease.acquire("web", "git-push")
    with pytest.raises(ValidationError, match="Invalid execution reservation"):
        reconcile_execution(lease.identifier)
    assert path.read_bytes() == original


def test_legacy_discovery_cannot_migrate_under_inspection(tmp_path):
    from dotcli.config_io import load_yaml_with_legacy_migration
    from dotcli.services.dotclirc import load_dotclirc

    legacy = tmp_path / "hosts.json"
    yaml = tmp_path / "hosts.yaml"
    legacy.write_text('{"host": {}}')
    dotjson = tmp_path / "dotclirc.json"
    dotyaml = tmp_path / "dotclirc.yaml"
    dotjson.write_text('{"common": {}, "hosts": {}}')
    with inspection_scope():
        assert load_yaml_with_legacy_migration(yaml, [legacy]) == {"host": {}}
        assert load_dotclirc(dotyaml, [dotjson]) == {"common": {}, "hosts": {}}
    assert not yaml.exists() and not dotyaml.exists()
    assert legacy.exists() and dotjson.exists()
    assert not execution_root().exists()


def test_recovery_store_protected_from_managed_transaction():
    from dotcli.resource_locks import resource

    with (
        coordinated_execution("cli", "apply"),
        pytest.raises(ValueError, match="execution store"),
    ):
        resource(execution_root() / "active.json")


def test_reload_does_not_reclassify_live_worker_as_interrupted(managers):
    first, _ = managers
    entered, release = threading.Event(), threading.Event()

    def runner(emit):
        entered.set()
        assert release.wait(10)
        return _success_state()

    job = start(first, runner)
    try:
        assert entered.wait(8)
        reloaded = OperationStreamManager()
        assert reloaded.get_job(job.job_id) is None
        with pytest.raises(ValidationError, match="already running"):
            start(
                reloaded,
                lambda emit: pytest.fail("reloaded manager bypassed admission"),
                inline=True,
            )
    finally:
        release.set()
        wait_for(lambda: not job.terminal_pending)


def test_web_symlink_apply_cannot_bypass_cli_admission(monkeypatch):
    from fastapi.testclient import TestClient

    from dotcli.web.app import create_app
    from tests.test_web_e2e import _symlink_state

    monkeypatch.setattr(
        "dotcli.web.state.load_symlinks_state", lambda **kwargs: _symlink_state()
    )
    monkeypatch.setattr(
        "dotcli.web.state.apply_symlinks_state",
        lambda **kwargs: pytest.fail("apply bypassed coordinator"),
    )
    with TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    ) as client:
        token = client.get("/symlinks").cookies.get("dotcli_csrf_token")
        with coordinated_execution("cli", "apply"):
            response = client.post(
                "/symlinks/apply",
                data={
                    "csrf_token": token,
                    "host": "termux",
                    "confirm_apply": "1",
                    "preview_id": "preview-test",
                    "plan_digest": "digest-test",
                },
            )
            assert response.status_code == 400
            assert "already running" in response.text


def test_unrelated_live_journal_does_not_make_completed_operation_uncertain(tmp_path):
    from dotcli.asset_transactions import FilesystemTransaction

    target = tmp_path / "bookkeeping"
    entered, release = threading.Event(), threading.Event()

    def background():
        with FilesystemTransaction([target]) as transaction:
            entered.set()
            assert release.wait(10)
            transaction.commit()

    worker = threading.Thread(target=background)
    worker.start()
    try:
        assert entered.wait(8)
        with coordinated_execution("cli", "apply"):
            assert execution_status()["status"] == "running"
        assert execution_status()["status"] == "idle"
    finally:
        release.set()
        worker.join(10)
    assert not worker.is_alive()


def test_own_live_journal_blocks_successful_execution_release(tmp_path):
    from dotcli.asset_transactions import FilesystemTransaction

    transaction = FilesystemTransaction([tmp_path / "target"])
    try:
        with (
            pytest.raises(ValidationError, match="unresolved filesystem"),
            coordinated_execution("cli", "apply"),
        ):
            transaction.__enter__()
        assert execution_status()["status"] == "recovery-required"
    finally:
        transaction.__exit__(None, None, None)


def test_worker_start_interrupted_after_thread_started_cannot_mutate(
    managers, monkeypatch
):
    first, _ = managers
    real_start = threading.Thread.start
    threads = []

    def interrupted_start(self):
        real_start(self)
        threads.append(self)
        raise KeyboardInterrupt("injected startup interruption")

    monkeypatch.setattr(threading.Thread, "start", interrupted_start)
    with pytest.raises(KeyboardInterrupt):
        start(first, lambda emit: pytest.fail("worker ran after startup failed"))
    for thread in threads:
        thread.join(5)
        assert not thread.is_alive()
    assert execution_status()["status"] == "idle"
