"""Cancellation tests at worker, transaction, subprocess and HTTP boundaries."""

from __future__ import annotations

import signal
import subprocess
import sys
import threading
import time

import pytest

from dotcli.asset_transactions import FilesystemTransaction, PathSnapshot
from dotcli.cancellation import (
    CancellationToken,
    OperationCancelled,
    cancellation_scope,
    checkpoint,
    run_cancellable,
)
from dotcli.config_io import atomic_write_text
from dotcli.errors import ValidationError
from dotcli.transaction_journal import list_transactions
from dotcli.web.operations_stream import OperationStreamManager
from tests.test_ov09_web_backend_operation_model import _success_state


def wait_for(predicate, timeout=8):
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() >= deadline:
            pytest.fail("timed out waiting for real cancellation boundary")
        time.sleep(0.01)


@pytest.fixture
def manager(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "dotcli.web.operations_stream.OPERATIONS_HISTORY_PATH",
        tmp_path / "history.json",
    )
    return OperationStreamManager()


def start(manager, runner, *, action="rsync-sync", dry_run=False):
    return manager.start_job(
        action=action,
        scope="alpha",
        dry_run=dry_run,
        selected_hosts=["alpha"],
        runner=runner,
    )


def test_preexecution_cancel_never_starts_worker(manager, monkeypatch):
    saved = []

    class DelayedThread:
        def __init__(self, *, target, daemon):
            saved.append(target)

        def start(self):
            pass

    monkeypatch.setattr("dotcli.web.operations_stream.threading.Thread", DelayedThread)
    job = start(manager, lambda emit: pytest.fail("cancelled worker ran"))
    manager.cancel_job(job.job_id)
    assert job.status == "cancel-requested"
    saved[0]()
    assert job.status == "cancelled"
    assert job.completed_at is not None and not job.worker_started
    assert "no worker ran" in job.summary


def test_cancel_is_not_swallowed_by_ordinary_exception_handler():
    token = CancellationToken()
    with cancellation_scope(token):
        token.request()
        with pytest.raises(OperationCancelled):
            try:
                checkpoint()
            # assert cancellation escapes any ordinary exception handler
            except Exception:  # noqa: BLE001
                pytest.fail("ordinary error mapper swallowed cancellation")


@pytest.mark.parametrize("signum", [signal.SIGINT, signal.SIGTERM])
def test_cli_signal_rolls_back_actual_transaction(crash_environment, signum):
    work, env, _ = crash_environment
    target = work / "target"
    ready = work / "ready"
    target.write_text("original")
    script = r"""
from pathlib import Path
import sys
from dotcli.asset_transactions import FilesystemTransaction
from dotcli.cancellation import cli_cancellation, OperationCancelled, wait_or_cancel
from dotcli.config_io import atomic_write_text
p, ready = map(Path, sys.argv[1:])
try:
    with cli_cancellation():
        with FilesystemTransaction([p]):
            atomic_write_text(p, 'changed')
            ready.write_text('ready')
            wait_or_cancel(30)
except OperationCancelled:
    raise SystemExit(130)
"""
    child = subprocess.Popen(
        [sys.executable, "-c", script, str(target), str(ready)], env=env
    )
    try:
        wait_for(ready.exists)
        assert target.read_text() == "changed"
        child.send_signal(signum)
        assert child.wait(timeout=8) == 130
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()
    assert target.read_text() == "original"
    assert list_transactions() and all(
        row["phase"] == "rolled-back" for row in list_transactions()
    )


def test_guard_is_held_until_rollback_finishes(manager, monkeypatch, tmp_path):
    target = tmp_path / "target"
    target.write_text("original")
    ready, rolling_back, release = (
        threading.Event(),
        threading.Event(),
        threading.Event(),
    )
    original_restore = PathSnapshot.restore

    def pause_restore(self, path, *args, **kwargs):
        if path == target:
            rolling_back.set()
            assert release.wait(8)
        return original_restore(self, path, *args, **kwargs)

    monkeypatch.setattr(PathSnapshot, "restore", pause_restore)

    def runner(emit):
        with FilesystemTransaction([target]):
            atomic_write_text(target, "changed")
            ready.set()
            while True:
                checkpoint()
                time.sleep(0.01)

    job = start(manager, runner)
    try:
        assert ready.wait(8)
        manager.cancel_job(job.job_id)
        assert rolling_back.wait(8)
        assert job.status == "stopping" and job.completed_at is None
        # A repeated request cannot revert stopping to cancel-requested.
        manager.cancel_job(job.job_id)
        assert job.status == "stopping"
        with pytest.raises(ValidationError, match="already running"):
            start(manager, lambda emit: _success_state())
    finally:
        release.set()
    wait_for(lambda: not job.terminal_pending)
    assert job.status == "cancelled"
    assert target.read_text() == "original"
    assert any(
        '"status": "cancelled"' in message for _, message in manager._events[job.job_id]
    )
    next_job = start(manager, lambda emit: _success_state())
    wait_for(lambda: not next_job.terminal_pending)
    assert not next_job.recovery_acknowledged


def test_rollback_failure_is_recovery_required(manager, monkeypatch, tmp_path):
    target = tmp_path / "target"
    target.write_text("original")
    ready = threading.Event()
    real = PathSnapshot.restore

    def fail_restore(self, path, *args, **kwargs):
        if path == target:
            raise OSError("injected rollback failure")
        return real(self, path, *args, **kwargs)

    monkeypatch.setattr(PathSnapshot, "restore", fail_restore)

    def runner(emit):
        with FilesystemTransaction([target]):
            atomic_write_text(target, "changed")
            ready.set()
            while True:
                checkpoint()
                time.sleep(0.01)

    job = start(manager, runner)
    assert ready.wait(8)
    manager.cancel_job(job.job_id)
    wait_for(lambda: not job.terminal_pending)
    assert job.status == "recovery-required"
    assert "rollback incomplete" in job.summary
    with pytest.raises(ValidationError, match="requires reconciliation"):
        start(manager, lambda emit: _success_state())


@pytest.mark.parametrize("mutating", [True, False])
def test_real_process_group_stops_before_terminal_status(manager, tmp_path, mutating):
    marker = tmp_path / "writes"
    ready = tmp_path / "ready"
    # Both leader and descendant ignore TERM. SIGKILL is necessary. The
    # descendant inherits the pipe and writes repeatedly until stopped.
    # These children need only the standard library; keep native cold-cache
    # site/plugin startup outside the real cancellation timing boundary.
    descendant = 'import signal,time,sys; from pathlib import Path; signal.signal(signal.SIGTERM,signal.SIG_IGN); p=Path(sys.argv[1]); exec(\'while True:\\n with p.open(\\"a\\") as f: f.write(\\"x\\")\\n time.sleep(.02)\')'
    leader = r"""
import signal, subprocess, sys, time
from pathlib import Path
signal.signal(signal.SIGTERM, signal.SIG_IGN)
subprocess.Popen([sys.executable, '-I', '-B', '-S', '-c', sys.argv[3], sys.argv[1]])
Path(sys.argv[2]).write_text('ready')
while True: time.sleep(.1)
"""

    def runner(emit):
        run_cancellable(
            [
                sys.executable,
                "-I",
                "-B",
                "-S",
                "-c",
                leader,
                str(marker),
                str(ready),
                descendant,
            ],
            mutating=mutating,
            capture_output=True,
            check=True,
        )
        return _success_state()

    job = start(manager, runner, action="rsync-exec" if mutating else "git-status")
    try:
        wait_for(
            lambda: ready.exists() and marker.exists() and marker.stat().st_size >= 2
        )
    finally:
        manager.cancel_job(job.job_id)
    wait_for(lambda: not job.terminal_pending)
    assert job.status == ("recovery-required" if mutating else "cancelled")
    size = marker.stat().st_size
    time.sleep(0.15)
    assert marker.stat().st_size == size
    if mutating:
        reloaded = OperationStreamManager()
        assert reloaded.get_job(job.job_id).status == "recovery-required"
        with pytest.raises(ValidationError, match="requires reconciliation"):
            start(reloaded, lambda emit: _success_state())
        reloaded.acknowledge_recovery(job.job_id)
        assert OperationStreamManager().get_job(job.job_id).recovery_acknowledged
        next_job = start(reloaded, lambda emit: _success_state())
        wait_for(lambda: not next_job.terminal_pending)
        assert next_job.status == "success"


def test_between_hosts_preserves_completed_target_and_skips_next(manager, monkeypatch):
    from dotcli.web.state import run_operation_action_with_stream

    monkeypatch.setattr(
        "dotcli.web.state.resolve_runtime",
        lambda host=None, context=None: ("termux", "default"),
    )
    monkeypatch.setattr("dotcli.web.state._operation_hosts", lambda: ["alpha", "beta"])
    monkeypatch.setattr(
        "dotcli.rsync._load_hosts_config",
        lambda: {name: {"ssh_host": name} for name in ["alpha", "beta"]},
    )
    monkeypatch.setattr(
        "dotcli.web.state.shutil.which", lambda name: f"/usr/bin/{name}"
    )
    first = threading.Event()
    release = threading.Event()
    calls = []

    def execute(host, **kwargs):
        calls.append(host)
        first.set()
        assert release.wait(8)
        return True

    monkeypatch.setattr("dotcli.web.state.rsync_service.rsync_sync", execute)
    job = manager.start_job(
        action="rsync-sync",
        scope="all",
        dry_run=False,
        selected_hosts=["alpha", "beta"],
        runner=lambda emit: run_operation_action_with_stream(
            "rsync-sync", hosts=["alpha", "beta"], dry_run=False, emit=emit
        ),
    )
    try:
        assert first.wait(8)
        manager.cancel_job(job.job_id)
    finally:
        release.set()
    wait_for(lambda: not job.terminal_pending)
    assert calls == ["alpha"]
    assert job.status == "cancelled"
    assert "target alpha" in job.summary


def test_unexpected_keyboardinterrupt_does_not_strand_worker(manager):
    def runner(emit):
        raise KeyboardInterrupt()

    job = start(manager, runner)
    wait_for(lambda: not job.terminal_pending)
    assert job.status == "recovery-required" and job.completed_at is not None
    assert "KeyboardInterrupt" in job.summary


def test_cancel_after_completion_does_not_relabel_success(manager):
    job = start(manager, lambda emit: _success_state())
    wait_for(lambda: not job.terminal_pending)
    manager.cancel_job(job.job_id)
    assert job.status == "success" and not job.cancel_requested


def test_real_git_cli_push_cancel_stops_local_hook(tmp_path):
    from dotcli import git

    repo = tmp_path / "repo"
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "initial",
            "--allow-empty",
        ],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(repo), "remote", "add", "origin", str(remote)], check=True
    )
    branch = subprocess.check_output(
        ["git", "-C", str(repo), "branch", "--show-current"], text=True
    ).strip()
    subprocess.run(
        ["git", "-C", str(repo), "config", "push.default", "current"], check=True
    )
    ready = tmp_path / "hook-ready"
    hook = repo / ".git/hooks/pre-push"
    hook.write_text(
        f"#!/bin/sh\nprintf ready > '{ready}'\ntrap '' TERM\nwhile :; do sleep 1; done\n"
    )
    hook.chmod(0o755)
    token = CancellationToken()
    errors = []
    old = git.repository_root
    git.repository_root = lambda **kwargs: repo

    def push():
        with cancellation_scope(token):
            try:
                git.git_push()
            except OperationCancelled as exc:
                errors.append(exc)

    worker = threading.Thread(target=push)
    worker.start()
    try:
        wait_for(ready.exists)
    finally:
        token.request()
        worker.join(8)
        git.repository_root = old
    assert not worker.is_alive()
    assert len(errors) == 1 and errors[0].recovery_required
    observed = subprocess.run(
        [
            "git",
            "--git-dir",
            str(remote),
            "show-ref",
            "--verify",
            f"refs/heads/{branch}",
        ],
        check=False,
        capture_output=True,
    )
    assert observed.returncode != 0


def test_http_cancel_and_reconciliation_requires_csrf_and_confirmation(
    manager, monkeypatch
):
    from fastapi.testclient import TestClient

    from dotcli.web.app import create_app

    monkeypatch.setattr("dotcli.web.operations_stream.stream_manager", manager)
    monkeypatch.setattr("dotcli.web.state._operation_hosts", lambda: ["alpha"])
    monkeypatch.setattr(
        "dotcli.rsync._load_hosts_config",
        lambda: {name: {"ssh_host": name} for name in ["alpha"]},
    )
    monkeypatch.setattr(
        "dotcli.web.state.shutil.which", lambda name: f"/usr/bin/{name}"
    )
    ready, release = threading.Event(), threading.Event()

    def runner(emit):
        ready.set()
        assert release.wait(8)
        raise OperationCancelled(recovery_required=True)

    job = start(manager, runner)
    try:
        assert ready.wait(8)
        with TestClient(
            create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
        ) as client:
            detail = client.get(f"/operations/jobs/{job.job_id}")
            token = detail.cookies.get("dotcli_csrf_token")
            assert "Request cancellation" in detail.text
            assert (
                client.post(
                    f"/operations/jobs/{job.job_id}/cancel", data={}
                ).status_code
                == 400
            )
            response = client.post(
                f"/operations/jobs/{job.job_id}/cancel",
                data={"csrf_token": token},
                follow_redirects=False,
            )
            assert response.status_code == 303 and job.cancel_requested
            # Non-streamed live mutation cannot bypass the same admission guard.
            refused = client.post(
                "/operations/run",
                data={
                    "csrf_token": token,
                    "action": "rsync-sync",
                    "host": "alpha",
                    "confirm_live": "1",
                },
            )
            assert refused.status_code == 400 and "already running" in refused.text
            release.set()
            wait_for(lambda: not job.terminal_pending)
            assert job.status == "recovery-required"
            assert (
                "Record manual reconciliation"
                in client.get(f"/operations/jobs/{job.job_id}").text
            )
            route = f"/operations/jobs/{job.job_id}/reconcile"
            assert client.post(route, data={"confirmed": "yes"}).status_code == 400
            assert client.post(route, data={"csrf_token": token}).status_code == 400
            assert not job.recovery_acknowledged
            response = client.post(
                route,
                data={"csrf_token": token, "confirmed": "yes"},
                follow_redirects=False,
            )
            assert response.status_code == 303
            assert job.recovery_acknowledged and job.status == "recovery-required"
    finally:
        release.set()


def test_completed_command_wins_late_cancellation():
    token = CancellationToken()
    with cancellation_scope(token):
        result = run_cancellable(
            [sys.executable, "-I", "-B", "-S", "-c", "print('done')"],
            mutating=False,
            capture_output=True,
            text=True,
            check=True,
        )
        token.request()
        assert result.returncode == 0 and result.stdout.strip() == "done"
        with pytest.raises(OperationCancelled):
            run_cancellable(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    "-S",
                    "-c",
                    "raise AssertionError('must not launch')",
                ]
            )


def test_transport_cancel_does_not_retry_or_wake(manager, monkeypatch, tmp_path):
    from dotcli import rsync

    ready = tmp_path / "transport-ready"
    command = [
        sys.executable,
        "-I",
        "-B",
        "-S",
        "-c",
        "from pathlib import Path; import sys,time; Path(sys.argv[1]).touch(); time.sleep(30)",
        str(ready),
    ]
    monkeypatch.setattr(
        rsync,
        "_load_hosts_config",
        lambda: {"alpha": {"enabled": True, "ssh_host": "alpha"}},
    )
    monkeypatch.setattr(rsync, "_ssh_command_for", lambda metadata, remote: command)
    monkeypatch.setattr(
        rsync,
        "termux_trigger",
        lambda *args: pytest.fail("cancelled operation must not wake or retry"),
    )

    def runner(emit):
        rsync.rsync_exec_result("alpha", "fixture")
        return _success_state()

    job = start(manager, runner, action="rsync-exec")
    try:
        wait_for(ready.exists)
    finally:
        manager.cancel_job(job.job_id)
    wait_for(lambda: not job.terminal_pending)
    assert job.status == "recovery-required"
