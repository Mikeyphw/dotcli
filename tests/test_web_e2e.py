from fastapi.testclient import TestClient

from dotcli.web.app import create_app
from dotcli.web.state import (
    OperationActionResult,
    OperationHostRow,
    OperationResultEntry,
    OperationsPageState,
    SymlinkApplySummary,
    SymlinkPlanRow,
    SymlinksPageState,
)


def _symlink_state(*, error=None, apply_summary=None):
    return SymlinksPageState(
        current_host="termux",
        available_hosts=["termux", "work"],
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
        error=error,
        apply_summary=apply_summary,
    )


def _operations_state(*, selected_hosts=None, result=None, error_state=None):
    return OperationsPageState(
        current_host="termux",
        hosts=[OperationHostRow(host="alpha", online=True, reachable="online")],
        git_available=True,
        rsync_available=True,
        selected_hosts=selected_hosts or [],
        diagnostics=[
            "Operations are available through the shared git and rsync services."
        ],
        result=result,
        error_state=error_state,
    )


def test_symlinks_preview_post_renders_plan(monkeypatch):
    monkeypatch.setattr(
        "dotcli.web.state.preview_symlinks_state",
        lambda host=None, all_hosts=False: _symlink_state(),
    )

    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )
    token = client.get("/symlinks").cookies.get("dotcli_csrf_token")
    response = client.post(
        "/symlinks/preview", data={"host": "termux", "csrf_token": token}
    )

    assert response.status_code == 200
    assert "Planned links" in response.text
    assert "/tmp/.gitconfig" in response.text


def test_symlinks_apply_requires_confirmation(monkeypatch):
    monkeypatch.setattr(
        "dotcli.web.state.load_symlinks_state",
        lambda host=None, all_hosts=False: _symlink_state(),
    )

    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )
    token = client.get("/symlinks").cookies.get("dotcli_csrf_token")
    response = client.post(
        "/symlinks/apply", data={"host": "termux", "csrf_token": token}
    )

    assert response.status_code == 400
    assert "Live symlink apply requires confirmation" in response.text
    assert "Suggested next steps" in response.text


def test_symlinks_apply_with_confirmation_renders_result(monkeypatch):
    monkeypatch.setattr(
        "dotcli.web.state.load_symlinks_state",
        lambda host=None, all_hosts=False: _symlink_state(),
    )
    monkeypatch.setattr(
        "dotcli.web.state.apply_symlinks_state",
        lambda host=None, all_hosts=False, force=False, **kwargs: _symlink_state(
            apply_summary=SymlinkApplySummary(
                created=1,
                skipped=0,
                errors=0,
                backups=0,
                error_messages=[],
            )
        ),
    )

    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )
    token = client.get("/symlinks").cookies.get("dotcli_csrf_token")
    response = client.post(
        "/symlinks/apply",
        data={
            "host": "termux",
            "csrf_token": token,
            "confirm_apply": "1",
            "preview_id": "preview-test",
            "plan_digest": "digest-test",
        },
    )

    assert response.status_code == 200
    assert "Apply result" in response.text
    assert "Created" in response.text


def test_operations_dry_run_renders_result_without_confirmation(monkeypatch):
    # The mocked execution target must also exist in the preflight inventory.
    monkeypatch.setattr("dotcli.web.state._operation_hosts", lambda: ["alpha"])
    result = OperationActionResult(
        action="rsync sync",
        scope="alpha",
        ok=True,
        dry_run=True,
        entries=[OperationResultEntry(target="alpha", ok=True, output="preview alpha")],
        selected_hosts=["alpha"],
        summary="Completed for 1 target(s).",
    )
    monkeypatch.setattr(
        "dotcli.web.state.run_operation_action",
        lambda action, host=None, hosts=None, all_hosts=False, command=None, dry_run=True, verbose=False: _operations_state(
            selected_hosts=hosts or [],
            result=result,
        ),
    )

    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )
    token = client.get("/operations").cookies.get("dotcli_csrf_token")
    response = client.post(
        "/operations/run",
        data={
            "action": "rsync-sync",
            "hosts": ["alpha"],
            "csrf_token": token,
            "dry_run": "1",
        },
    )

    assert response.status_code == 200
    assert "Result" in response.text
    assert "preview alpha" in response.text


def test_operations_live_run_without_dry_run_requires_confirmation(monkeypatch):
    monkeypatch.setattr(
        "dotcli.web.state.load_operations_state",
        lambda host=None, selected_hosts=None: _operations_state(
            selected_hosts=selected_hosts or []
        ),
    )

    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )
    token = client.get("/operations").cookies.get("dotcli_csrf_token")
    response = client.post(
        "/operations/run",
        data={
            "action": "rsync-sync",
            "hosts": ["alpha"],
            "csrf_token": token,
            "dry_run": "0",
        },
    )

    assert response.status_code == 400
    assert "Live operations require confirmation" in response.text
    assert "Suggested next steps" in response.text


def test_operations_live_run_with_confirmation_renders_result(monkeypatch):
    # The mocked execution target must also exist in the preflight inventory.
    monkeypatch.setattr("dotcli.web.state._operation_hosts", lambda: ["alpha"])
    result = OperationActionResult(
        action="rsync sync",
        scope="alpha",
        ok=True,
        dry_run=False,
        entries=[OperationResultEntry(target="alpha", ok=True, output="synced alpha")],
        selected_hosts=["alpha"],
        summary="Completed for 1 target(s).",
    )
    monkeypatch.setattr(
        "dotcli.web.state.run_operation_action",
        lambda action, host=None, hosts=None, all_hosts=False, command=None, dry_run=True, verbose=False: _operations_state(
            selected_hosts=hosts or [],
            result=result,
        ),
    )

    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )
    token = client.get("/operations").cookies.get("dotcli_csrf_token")
    response = client.post(
        "/operations/run",
        data={
            "action": "rsync-sync",
            "hosts": ["alpha"],
            "csrf_token": token,
            "confirm_live": "1",
        },
    )

    assert response.status_code == 200
    assert "Result" in response.text
    assert "synced alpha" in response.text
