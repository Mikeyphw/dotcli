from __future__ import annotations

import json
import threading
import time
from collections import deque

import pytest

from dotcli.errors import ValidationError
from dotcli.web.operations_stream import OperationStreamJob, OperationStreamManager
from dotcli.web.state import (
    ActionResultEntry,
    ActionResultState,
    OperationHostRow,
    OperationsPageState,
    load_operations_state,
    run_operation_action,
)


def _success_state(action: str = "rsync sync", target: str = "alpha") -> OperationsPageState:
    result = ActionResultState(
        action=action,
        scope=target,
        ok=True,
        dry_run=False,
        entries=[ActionResultEntry(target=target, ok=True, output="ok")],
        selected_hosts=[target],
        summary="done",
    )
    return OperationsPageState(
        current_host="termux",
        hosts=[OperationHostRow(host=target, online=False, reachable="not probed")],
        git_available=True,
        rsync_available=True,
        selected_hosts=[target],
        result=result,
        diagnostics=[],
    )


def test_ov09_operations_state_does_not_probe_every_host_by_default(monkeypatch):
    monkeypatch.setattr("dotcli.web.state.resolve_runtime", lambda host=None, context=None: ("termux", "default"))
    monkeypatch.setattr("dotcli.web.state.shutil.which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr("dotcli.web.state._operation_hosts", lambda: ["alpha", "beta"])

    def explode(host: str) -> bool:
        raise AssertionError("host probing must be lazy")

    monkeypatch.setattr("dotcli.web.state.rsync_service.is_host_online", explode)

    state = load_operations_state(host="termux")

    assert state.rsync_available is True
    assert [row.reachable for row in state.hosts] == ["not probed", "not probed"]


def test_ov09_web_git_result_preserves_local_selection(monkeypatch):
    monkeypatch.setattr("dotcli.web.state.resolve_runtime", lambda host=None, context=None: ("termux", "default"))
    monkeypatch.setattr("dotcli.web.state.shutil.which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr("dotcli.web.state._operation_hosts", lambda: ["alpha"])
    monkeypatch.setattr("dotcli.web.state.git_service.git_status", lambda **kwargs: True)

    state = run_operation_action("git-status", dry_run=True)

    assert state.result is not None
    assert state.result.entries[0].target == "local"
    assert state.result.selected_hosts == ["local"]
    assert state.selected_hosts == ["local"]


def test_ov09_git_push_web_path_does_not_auto_add(monkeypatch):
    captured = {}
    monkeypatch.setattr("dotcli.web.state.resolve_runtime", lambda host=None, context=None: ("termux", "default"))
    monkeypatch.setattr("dotcli.web.state.shutil.which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr("dotcli.web.state._operation_hosts", lambda: [])

    def fake_push(**kwargs):
        captured.update(kwargs)
        return True

    monkeypatch.setattr("dotcli.web.state.git_service.git_push", fake_push)

    run_operation_action("git-push", dry_run=True)

    assert captured["auto_add"] is False


def test_ov09_live_mutation_admission_blocks_second_job(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "dotcli.web.operations_stream.OPERATIONS_HISTORY_PATH",
        tmp_path / "history.json",
    )
    manager = OperationStreamManager()
    release = threading.Event()

    def blocking_runner(emit):
        release.wait(timeout=2)
        return _success_state()

    first = manager.start_job(
        action="rsync-sync",
        scope="alpha",
        dry_run=False,
        selected_hosts=["alpha"],
        runner=blocking_runner,
    )
    try:
        with pytest.raises(ValidationError, match="already running"):
            manager.start_job(
                action="rsync-exec",
                scope="alpha",
                dry_run=False,
                selected_hosts=["alpha"],
                runner=lambda emit: _success_state("rsync exec"),
            )
    finally:
        release.set()

    deadline = time.time() + 3
    while first.completed_at is None and time.time() < deadline:
        time.sleep(0.01)
    assert first.completed_at is not None


def test_ov09_done_event_snapshot_has_terminal_timestamp(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "dotcli.web.operations_stream.OPERATIONS_HISTORY_PATH",
        tmp_path / "history.json",
    )
    manager = OperationStreamManager()
    job = manager.start_job(
        action="rsync-sync",
        scope="alpha",
        dry_run=True,
        selected_hosts=["alpha"],
        runner=lambda emit: _success_state(),
    )
    deadline = time.time() + 3
    done_payloads = []
    while time.time() < deadline:
        events = list(manager._events[job.job_id])
        done_payloads = [
            json.loads(payload)
            for _, payload in events
            if json.loads(payload).get("type") == "done"
        ]
        if done_payloads:
            break
        time.sleep(0.01)

    assert done_payloads
    assert done_payloads[-1]["snapshot"]["completed_at"] is not None
    assert done_payloads[-1]["snapshot"]["finished_at"]


def test_ov09_sse_end_event_gets_fresh_monotonic_id(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "dotcli.web.operations_stream.OPERATIONS_HISTORY_PATH",
        tmp_path / "history.json",
    )
    manager = OperationStreamManager()
    job = OperationStreamJob(
        job_id="ended",
        action="git-status",
        scope="local",
        dry_run=True,
        selected_hosts=["local"],
        completed_at=time.time(),
        status="success",
    )
    manager._jobs[job.job_id] = job
    manager._events[job.job_id] = deque([(1, json.dumps({"type": "done"}))])
    manager._next_event_id[job.job_id] = 2
    manager._conditions[job.job_id] = threading.Condition()

    chunks = list(manager.event_stream(job.job_id))
    ids = [int(line.split(":", 1)[1].strip()) for chunk in chunks for line in chunk.splitlines() if line.startswith("id:")]

    assert ids[-1] > ids[-2]
    assert "event: end" in chunks[-1]


def test_ov09_history_redacts_and_bounds_persisted_jobs(monkeypatch, tmp_path):
    history = tmp_path / "history.json"
    monkeypatch.setattr("dotcli.web.operations_stream.OPERATIONS_HISTORY_PATH", history)
    manager = OperationStreamManager()
    for index in range(115):
        job = OperationStreamJob(
            job_id=f"job-{index}",
            action="rsync-exec",
            scope="alpha",
            dry_run=True,
            selected_hosts=["alpha"],
            status="success",
            summary=f"token=secret-{index}",
            lines=[f"password=pw-{index}", "safe line"],
            created_at=float(index),
            completed_at=float(index) + 0.5,
        )
        manager._jobs[job.job_id] = job

    manager._persist_history()
    payload = json.loads(history.read_text())
    rendered = history.read_text()

    assert len(payload["jobs"]) == 100
    assert "secret-" not in rendered
    assert "pw-" not in rendered
    assert "[redacted]" in rendered


def test_ov09_operation_cancel_requests_nonterminal_transition(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "dotcli.web.operations_stream.OPERATIONS_HISTORY_PATH",
        tmp_path / "history.json",
    )
    manager = OperationStreamManager()
    job = OperationStreamJob(
        job_id="cancel-me",
        action="rsync-sync",
        scope="alpha",
        dry_run=False,
        selected_hosts=["alpha"],
    )
    manager._jobs[job.job_id] = job
    manager._events[job.job_id] = deque()
    manager._next_event_id[job.job_id] = 1
    manager._conditions[job.job_id] = threading.Condition()

    cancelled = manager.cancel_job("cancel-me")

    assert cancelled is job
    assert job.status == "cancel-requested"
    assert job.cancel_requested is True
    assert job.completed_at is None


def test_stabilization_cancel_retains_mutation_guard_until_worker_stops(monkeypatch, tmp_path):
    monkeypatch.setattr("dotcli.web.operations_stream.OPERATIONS_HISTORY_PATH", tmp_path / "history.json")
    manager = OperationStreamManager()
    started, release = threading.Event(), threading.Event()

    def runner(emit):
        started.set()
        assert release.wait(5)
        return _success_state()

    job = manager.start_job(action="rsync-sync", scope="alpha", dry_run=False, selected_hosts=["alpha"], runner=runner)
    try:
        assert started.wait(2)
        manager.cancel_job(job.job_id)
        assert job.completed_at is None
        assert job.status == "cancel-requested"
        with pytest.raises(ValidationError, match="already running"):
            manager.start_job(action="rsync-exec", scope="alpha", dry_run=False, selected_hosts=["alpha"], runner=lambda emit: _success_state())
    finally:
        release.set()
    deadline = time.monotonic() + 5
    while job.completed_at is None and time.monotonic() < deadline:
        time.sleep(0.01)
    assert job.completed_at is not None
    assert job.status == "success"
    assert "ran to completion" in job.summary
