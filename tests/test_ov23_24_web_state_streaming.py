from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from dotcli.errors import ValidationError
from dotcli.services.diagnostics import DiagnosticFinding
from dotcli.web.operations_stream import OperationStreamJob, OperationStreamManager
from dotcli.web.state import (
    ActionResultEntry,
    ActionResultState,
    DiagnosticsPageState,
    OperationsPageState,
    SymlinkPlanRow,
    apply_symlinks_state,
    load_dashboard_state,
    load_hosts_state,
    load_operations_state,
    preview_symlinks_state,
)


def _symlink_row(target: str = "/tmp/a") -> SymlinkPlanRow:
    return SymlinkPlanRow(
        host="termux",
        scope="common",
        source="dotfiles/common/a",
        target=target,
        file_type="file",
        executable=False,
        executable_hint=False,
    )


def test_ov23_hosts_keep_canonical_inventory_across_pagination(monkeypatch):
    hosts = {
        f"host-{index:02d}": {"user": "mike", "ip": f"10.0.0.{index + 1}"}
        for index in range(30)
    }
    monkeypatch.setattr(
        "dotcli.web.state.load_hosts_manifest", lambda **kwargs: (Path("hosts"), hosts)
    )

    first = load_hosts_state(host="host-00", page=1, page_size=25)
    second = load_hosts_state(host="host-00", page=2, page_size=25)

    assert len(first.rows) == 25
    assert len(second.rows) == 5
    assert len(first.known_hosts) == 30
    assert first.known_hosts == second.known_hosts
    assert first.pagination.total_count == 30


def test_ov23_dashboard_counts_only_actionable_diagnostics(monkeypatch):
    monkeypatch.setattr(
        "dotcli.web.state.load_hosts_state",
        lambda host=None: SimpleNamespace(
            current_host="termux", known_hosts=["termux"], rows=[]
        ),
    )
    monkeypatch.setattr(
        "dotcli.web.state.load_diagnostics_state",
        lambda host=None, context=None: DiagnosticsPageState(
            current_host="termux",
            context="default",
            messages=["No diagnostics reported by shared services."],
            findings=[],
        ),
    )
    state = load_dashboard_state()
    diagnostics = next(card for card in state.cards if card.title == "Diagnostics")
    assert diagnostics.value == "0"

    warning = DiagnosticFinding(
        source="zsh", code="missing", level="warning", message="missing zinit"
    )
    monkeypatch.setattr(
        "dotcli.web.state.load_diagnostics_state",
        lambda host=None, context=None: DiagnosticsPageState(
            current_host="termux",
            context="default",
            messages=[warning.message],
            findings=[warning],
        ),
    )
    state = load_dashboard_state()
    diagnostics = next(card for card in state.cards if card.title == "Diagnostics")
    assert diagnostics.value == "1"


def test_ov23_symlink_apply_is_bound_to_preview_and_rejects_stale_plan(monkeypatch):
    from dotcli.web import state as web_state

    web_state._symlink_previews.clear()
    current = {"row": _symlink_row("/tmp/a")}

    def fake_plan(host=None, all_hosts=False):
        row = current["row"]
        return "termux", ["termux"], [row], {"termux": [row]}

    monkeypatch.setattr("dotcli.web.state._load_symlink_plan", fake_plan)
    monkeypatch.setattr("dotcli.web.state._available_hosts", lambda: ["termux"])
    applied = []
    monkeypatch.setattr(
        "dotcli.web.state.apply_symlink_plan",
        lambda plan, tracking_base, force=False: applied.append(plan)
        or {"created": ["/tmp/a"], "skipped": [], "errors": [], "backups": []},
    )

    preview = preview_symlinks_state(host="termux")
    assert preview.preview_id
    assert preview.plan_digest

    current["row"] = _symlink_row("/tmp/b")
    with pytest.raises(ValidationError, match="changed after preview"):
        apply_symlinks_state(
            host="termux",
            preview_id=preview.preview_id,
            plan_digest=preview.plan_digest,
            require_preview=True,
        )
    assert applied == []


def test_ov23_symlink_stable_preview_applies_exact_stored_plan(monkeypatch):
    from dotcli.web import state as web_state

    web_state._symlink_previews.clear()
    row = _symlink_row()
    immutable_plan = {"termux": [row]}
    monkeypatch.setattr(
        "dotcli.web.state._load_symlink_plan",
        lambda host=None, all_hosts=False: (
            "termux",
            ["termux"],
            [row],
            immutable_plan,
        ),
    )
    monkeypatch.setattr("dotcli.web.state._available_hosts", lambda: ["termux"])
    seen = []
    monkeypatch.setattr(
        "dotcli.web.state.apply_symlink_plan",
        lambda plan, tracking_base, force=False: seen.append(plan)
        or {"created": ["/tmp/a"], "skipped": [], "errors": [], "backups": []},
    )

    preview = preview_symlinks_state(host="termux")
    result = apply_symlinks_state(
        host="termux",
        preview_id=preview.preview_id,
        plan_digest=preview.plan_digest,
        require_preview=True,
    )
    assert seen == [immutable_plan]
    assert result.apply_summary.created == 1


def test_ov23_expired_symlink_preview_is_rejected(monkeypatch):
    from dotcli.web import state as web_state

    web_state._symlink_previews.clear()
    row = _symlink_row()
    monkeypatch.setattr(
        "dotcli.web.state._load_symlink_plan",
        lambda host=None, all_hosts=False: (
            "termux",
            ["termux"],
            [row],
            {"termux": [row]},
        ),
    )
    monkeypatch.setattr("dotcli.web.state._available_hosts", lambda: ["termux"])
    preview = preview_symlinks_state(host="termux")
    web_state._symlink_previews[preview.preview_id]["expires_at"] = 0.0
    with pytest.raises(ValidationError, match="missing or expired"):
        apply_symlinks_state(
            host="termux",
            preview_id=preview.preview_id,
            plan_digest=preview.plan_digest,
            require_preview=True,
        )


def test_ov23_operation_availability_uses_runtime_capabilities(monkeypatch):
    monkeypatch.setattr(
        "dotcli.web.state.resolve_runtime",
        lambda host=None, context=None: ("termux", "default"),
    )
    monkeypatch.setattr("dotcli.web.state.shutil.which", lambda name: None)
    monkeypatch.setattr("dotcli.web.state._operation_hosts", list)
    state = load_operations_state(host="termux")
    assert state.git_available is False
    assert state.rsync_available is False
    assert any("git executable" in item.lower() for item in state.diagnostics)
    assert any("rsync executable" in item.lower() for item in state.diagnostics)

    monkeypatch.setattr(
        "dotcli.web.state.shutil.which", lambda name: f"/usr/bin/{name}"
    )
    monkeypatch.setattr("dotcli.web.state._operation_hosts", lambda: ["alpha"])
    monkeypatch.setattr(
        "dotcli.web.state.rsync_service.is_host_online", lambda host: True
    )
    state = load_operations_state(host="termux")
    assert state.git_available is True
    assert state.rsync_available is True


def test_ov23_tools_navigation_preserves_host_and_context(monkeypatch):
    from fastapi.testclient import TestClient

    from dotcli.web.app import create_app
    from dotcli.web.state import PaginationState, ToolPageState, ZshToolRow

    monkeypatch.setattr(
        "dotcli.web.state.load_tools_state",
        lambda host=None, context=None, search=None, sort="name", page=1, page_size=25: ToolPageState(
            current_host=host or "remote",
            context=context or "dev",
            rows=[
                ZshToolRow(
                    name="fzf",
                    phase="interactive",
                    order=1,
                    enabled=True,
                    available=True,
                    active_for_host=True,
                    description="finder",
                )
            ],
            diagnostics=[],
            search=search or "",
            sort=sort,
            pagination=PaginationState(
                page=1, page_size=25, total_count=30, total_pages=2
            ),
        ),
    )
    response = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    ).get("/tools?host=remote&context=dev&search=fzf&page=1&page_size=25")
    assert response.status_code == 200
    assert 'name="host" value="remote"' in response.text
    assert 'name="context" value="dev"' in response.text
    assert "host=remote" in response.text
    assert "context=dev" in response.text


def _register_job(manager: OperationStreamManager, job: OperationStreamJob) -> None:
    manager._jobs[job.job_id] = job
    manager._events[job.job_id] = __import__("collections").deque()
    manager._next_event_id[job.job_id] = 1
    manager._conditions[job.job_id] = threading.Condition()


def test_ov24_late_sse_snapshot_does_not_replay_existing_line_events(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(
        "dotcli.web.operations_stream.OPERATIONS_HISTORY_PATH",
        tmp_path / "history.json",
    )
    manager = OperationStreamManager()
    job = OperationStreamJob(
        job_id="late",
        action="rsync sync",
        scope="alpha",
        dry_run=True,
        selected_hosts=["alpha"],
    )
    _register_job(manager, job)
    with manager._conditions[job.job_id]:
        job.append_line("line one")
        manager._append_event_locked(
            job.job_id, json.dumps({"type": "line", "line": "line one"})
        )
        job.completed_at = time.time()
        job.status = "success"
    chunks = list(manager.event_stream(job.job_id))
    text = "".join(chunks)
    assert text.count("line one") == 1
    assert '"type": "line"' not in text
    assert "event_cursor" in text
    assert "id: 1" in text


def test_ov24_history_round_trips_structured_result(monkeypatch, tmp_path):
    history = tmp_path / "operations-history.json"
    monkeypatch.setattr("dotcli.web.operations_stream.OPERATIONS_HISTORY_PATH", history)
    manager = OperationStreamManager()
    job = OperationStreamJob(
        job_id="done",
        action="rsync sync",
        scope="alpha",
        dry_run=True,
        selected_hosts=["alpha"],
        status="success",
        summary="done",
        completed_at=20.0,
        created_at=10.0,
    )
    result = ActionResultState(
        action="rsync sync",
        scope="alpha",
        ok=True,
        dry_run=True,
        entries=[ActionResultEntry(target="alpha", ok=True, output="synced")],
        selected_hosts=["alpha"],
        summary="done",
    )
    job.result_state = OperationsPageState(
        current_host="termux",
        hosts=[],
        git_available=True,
        rsync_available=True,
        selected_hosts=["alpha"],
        result=result,
        diagnostics=[],
    )
    manager._jobs[job.job_id] = job
    manager._persist_history()

    reloaded = OperationStreamManager()
    snapshot = reloaded.get_job("done").snapshot()
    assert snapshot["result"]["ok"] is True
    assert snapshot["result"]["entries"] == [
        {"target": "alpha", "ok": True, "output": "synced"}
    ]
    assert json.loads(history.read_text())["schema_version"] == 2


def test_ov24_restart_converts_running_job_to_interrupted(monkeypatch, tmp_path):
    history = tmp_path / "operations-history.json"
    history.write_text(
        json.dumps(
            {
                "schema_version": 2,
                "jobs": [
                    {
                        "job_id": "running",
                        "action": "rsync sync",
                        "scope": "alpha",
                        "dry_run": True,
                        "selected_hosts": ["alpha"],
                        "status": "running",
                        "summary": "working",
                        "lines": ["started"],
                        "created_at": 1.0,
                        "completed_at": None,
                        "result": None,
                    }
                ],
            }
        )
    )
    monkeypatch.setattr("dotcli.web.operations_stream.OPERATIONS_HISTORY_PATH", history)
    manager = OperationStreamManager()
    job = manager.get_job("running")
    assert job.status == "interrupted"
    assert job.completed_at is not None
    assert "restart" in job.summary.lower()
    assert "event: end" in "".join(manager.event_stream("running"))


def test_ov24_corrupt_history_is_preserved_and_reported(monkeypatch, tmp_path):
    history = tmp_path / "operations-history.json"
    history.write_text('{"jobs": [')
    monkeypatch.setattr("dotcli.web.operations_stream.OPERATIONS_HISTORY_PATH", history)
    manager = OperationStreamManager()
    backups = list(tmp_path.glob("operations-history.json.corrupt-*"))
    assert not history.exists()
    assert len(backups) == 1
    assert manager.history_diagnostics
    assert "preserved" in manager.history_diagnostics[0].lower()


def test_ov24_history_write_failure_preserves_previous_file(monkeypatch, tmp_path):
    history = tmp_path / "operations-history.json"
    original = '{"schema_version": 2, "jobs": []}\n'
    history.write_text(original)
    monkeypatch.setattr("dotcli.web.operations_stream.OPERATIONS_HISTORY_PATH", history)
    manager = OperationStreamManager()
    monkeypatch.setattr(
        "dotcli.web.operations_stream.atomic_write_text",
        lambda path, text, **kwargs: (_ for _ in ()).throw(OSError("disk full")),
    )
    manager._persist_history()
    assert history.read_text() == original
    assert any("disk full" in item for item in manager.history_diagnostics)


def test_ov24_stream_job_targets_are_canonical(monkeypatch, tmp_path):
    from dotcli.web import operations_stream as stream

    captured = []

    class FakeManager:
        def start_job(self, **kwargs):
            captured.append(kwargs)
            return SimpleNamespace(snapshot=dict)

    monkeypatch.setattr(stream, "stream_manager", FakeManager())
    monkeypatch.setattr(stream.rsync_service, "get_hosts", lambda: ["beta", "alpha"])
    monkeypatch.setattr(stream, "get_host", lambda: "termux")

    stream.start_streamed_operation("rsync-sync", all_hosts=True)
    assert captured[-1]["selected_hosts"] == ["alpha", "beta"]
    stream.start_streamed_operation("rsync-sync", host="alpha")
    assert captured[-1]["selected_hosts"] == ["alpha"]
    stream.start_streamed_operation("rsync-sync")
    assert captured[-1]["selected_hosts"] == ["termux"]
    stream.start_streamed_operation("git-status")
    assert captured[-1]["selected_hosts"] == ["local"]


def test_ov24_reload_uses_uvicorn_factory_import_string(monkeypatch):
    from dotcli.web.server import run_web_server

    calls = []
    fake_uvicorn = SimpleNamespace(
        run=lambda *args, **kwargs: calls.append((args, kwargs))
    )
    monkeypatch.setitem(sys.modules, "uvicorn", fake_uvicorn)

    assert run_web_server(host="127.0.0.1", port=8123, reload=True) == 0
    args, kwargs = calls[-1]
    assert args == ("dotcli.web.server:create_runtime_app",)
    assert kwargs["reload"] is True
    assert kwargs["factory"] is True
