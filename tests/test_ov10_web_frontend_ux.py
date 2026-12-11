from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from dotcli.web.app import create_app
from dotcli.web.operations_stream import OperationStreamJob
from dotcli.web.state import (
    OperationHostRow,
    OperationsPageState,
    SymlinkApplySummary,
    SymlinkPlanRow,
    SymlinksPageState,
    ZshPageState,
)


def _csrf(client: TestClient, path: str = "/operations") -> str:
    response = client.get(path)
    assert response.status_code == 200
    token = client.cookies.get("dotcli_csrf_token")
    assert token
    return token


def _operations_state(*, selected_hosts=None, git=True, rsync=True):
    return OperationsPageState(
        current_host="termux",
        hosts=[OperationHostRow(host="alpha", online=False, reachable="not probed")],
        git_available=git,
        rsync_available=rsync,
        selected_hosts=selected_hosts or [],
        diagnostics=[
            "Operations are available through the shared git and rsync services."
        ],
    )


def _symlink_state(*, apply_summary=None):
    return SymlinksPageState(
        current_host="termux",
        available_hosts=["termux"],
        selected_hosts=["termux"],
        rows=[
            SymlinkPlanRow(
                host="termux",
                scope="common",
                source="dotfiles/gitconfig",
                target="/tmp/.gitconfig",
                file_type="file",
                executable=False,
                executable_hint=False,
            )
        ],
        total_links=1,
        summary="1 links planned across 1 host(s)",
        preview_id="preview-1",
        plan_digest="digest-1",
        apply_summary=apply_summary,
    )


def test_operations_run_uses_prg_and_refresh_does_not_reenqueue(monkeypatch):
    calls = []

    class FakeJob:
        def snapshot(self):
            return {
                "job_id": "job-ov10",
                "action": "rsync-sync",
                "scope": "alpha",
                "dry_run": True,
                "mode": "dry-run",
                "selected_hosts": ["alpha"],
                "target_count": 1,
                "status": "running",
                "summary": "Streaming",
                "lines": ["boot"],
                "finished_at": None,
                "duration_text": "—",
            }

    monkeypatch.setattr(
        "dotcli.web.state.load_operations_state",
        lambda host=None, selected_hosts=None, probe_reachability=False: _operations_state(
            selected_hosts=selected_hosts or []
        ),
    )

    def fake_start(action, **kwargs):
        calls.append((action, kwargs))
        return FakeJob()

    monkeypatch.setattr(
        "dotcli.web.operations_stream.start_streamed_operation", fake_start
    )

    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )
    token = _csrf(client)
    response = client.post(
        "/operations/run",
        data={
            "csrf_token": token,
            "action": "rsync-sync",
            "hosts": ["alpha"],
            "dry_run": "1",
            "stream": "1",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"].startswith("/operations?job_id=job-ov10&flash=")
    assert len(calls) == 1

    first_get = client.get(response.headers["location"])
    second_get = client.get(response.headers["location"])
    assert first_get.status_code == 200
    assert second_get.status_code == 200
    assert "Live log stream" in first_get.text
    assert "Live log stream" in second_get.text
    assert len(calls) == 1


def test_symlink_apply_success_uses_prg(monkeypatch):
    monkeypatch.setattr(
        "dotcli.web.state.load_symlinks_state",
        lambda host=None, all_hosts=False: _symlink_state(),
    )
    monkeypatch.setattr(
        "dotcli.web.state.apply_symlinks_state",
        lambda **kwargs: _symlink_state(
            apply_summary=SymlinkApplySummary(
                created=1, skipped=0, errors=0, backups=0, error_messages=[]
            )
        ),
    )

    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )
    token = _csrf(client, "/symlinks")
    response = client.post(
        "/symlinks/apply",
        data={
            "csrf_token": token,
            "host": "termux",
            "confirm_apply": "1",
            "preview_id": "preview-1",
            "plan_digest": "digest-1",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"].startswith("/symlinks?flash=")
    redirected = client.get(response.headers["location"])
    assert redirected.status_code == 200
    assert "Apply result" in redirected.text
    assert "Created" in redirected.text


def test_operations_run_validates_action_before_enqueue(monkeypatch):
    started = []
    monkeypatch.setattr(
        "dotcli.web.state.load_operations_state",
        lambda host=None, selected_hosts=None, probe_reachability=False: _operations_state(
            selected_hosts=selected_hosts or []
        ),
    )
    monkeypatch.setattr(
        "dotcli.web.operations_stream.start_streamed_operation",
        lambda *args, **kwargs: started.append(args),
    )

    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )
    token = _csrf(client)
    response = client.post(
        "/operations/run",
        data={"csrf_token": token, "action": "rm-rf", "stream": "1", "dry_run": "1"},
    )

    assert response.status_code == 400
    assert "Unsupported operation action" in response.text
    assert started == []


def test_operations_run_validates_advertised_capability_before_enqueue(monkeypatch):
    monkeypatch.setattr(
        "dotcli.web.state.load_operations_state",
        lambda host=None, selected_hosts=None, probe_reachability=False: _operations_state(
            selected_hosts=selected_hosts or [], rsync=False
        ),
    )

    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )
    token = _csrf(client)
    response = client.post(
        "/operations/run",
        data={
            "csrf_token": token,
            "action": "rsync-sync",
            "hosts": ["alpha"],
            "stream": "1",
            "dry_run": "1",
        },
    )

    assert response.status_code == 400
    assert "Rsync operations are unavailable" in response.text


def test_zsh_inline_failure_uses_error_status(monkeypatch):
    monkeypatch.setattr(
        "dotcli.web.state.load_zsh_state",
        lambda host=None, context=None: ZshPageState(
            current_host="termux",
            context="default",
            rendered_files=[],
            source_rows=[],
            tools=[],
            diagnostics=[],
            error="startup source is invalid",
        ),
    )

    client = TestClient(
        create_app(),
        base_url="http://localhost",
        client=("127.0.0.1", 50000),
        raise_server_exceptions=False,
    )
    response = client.get("/zsh")
    assert response.status_code >= 400
    assert "startup source is invalid" in response.text


def test_navigation_preserves_host_context(monkeypatch):
    monkeypatch.setattr(
        "dotcli.web.state.load_zsh_state",
        lambda host=None, context=None: ZshPageState(
            current_host=host or "termux",
            context=context or "default",
            rendered_files=[],
            source_rows=[],
            tools=[],
            diagnostics=[],
        ),
    )

    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )
    response = client.get("/zsh?host=alpha&context=work")
    assert response.status_code == 200
    assert 'href="/operations?host=alpha&amp;context=work"' in response.text
    assert 'href="/diagnostics?host=alpha&amp;context=work"' in response.text


def test_static_assets_support_reconnect_reconciliation_whitespace_and_aria():
    js = (
        Path(__file__).resolve().parents[1] / "dotcli" / "web" / "static" / "app.js"
    ).read_text(encoding="utf-8")
    css = (
        Path(__file__).resolve().parents[1] / "dotcli" / "web" / "static" / "app.css"
    ).read_text(encoding="utf-8")
    operations = (
        Path(__file__).resolve().parents[1]
        / "dotcli"
        / "web"
        / "templates"
        / "operations.html"
    ).read_text(encoding="utf-8")

    assert ".trim()" not in js
    assert "source.close();" not in js.split("source.onerror = function ()", 1)[1]
    assert "Last-Event-ID" in js
    assert "reconcileSnapshot(snapshot)" in js
    assert "stream-duration" in operations
    assert 'aria-live="polite"' in operations
    assert 'role="status"' in operations
    assert ".sr-only" in css
    assert ".field-span-2" in css and "grid-column: auto" in css


def test_zsh_template_has_single_valid_table_wrappers():
    template = (
        Path(__file__).resolve().parents[1]
        / "dotcli"
        / "web"
        / "templates"
        / "zsh.html"
    ).read_text(encoding="utf-8")
    assert '<div class="table-wrap">\n    <div class="table-wrap">' not in template
    assert template.count('<div class="table-wrap">') == 2
    assert template.count("</table>") == 2


def test_streamed_job_preserves_log_whitespace():
    job = OperationStreamJob(
        job_id="whitespace",
        action="git-status",
        scope="local",
        dry_run=True,
        selected_hosts=["local"],
    )
    job.append_line("  padded output  ")
    assert job.snapshot()["lines"] == ["  padded output  "]
