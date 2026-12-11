from dotcli.errors import ValidationError
from dotcli.web.errors import build_diagnostics_warning_state
from dotcli.web.server import ensure_localhost_binding


def test_diagnostics_warning_state_is_built_for_actionable_messages():
    state = build_diagnostics_warning_state(
        ["missing rsync binary", "host config is invalid"]
    )

    assert state is not None
    assert state.tone == "warning"
    assert "warnings" in state.summary.lower()
    assert "missing rsync binary" in state.detail


def test_diagnostics_route_renders_warning_summary(monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setattr("dotcli.web.state.get_host", lambda: "termux")
    monkeypatch.setattr(
        "dotcli.web.state.zsh_service.zsh_doctor",
        lambda host, context: ["missing zsh plugin"],
    )
    monkeypatch.setattr("dotcli.web.state.binaries_service.binary_doctor", list)
    monkeypatch.setattr("dotcli.web.state.completions_service.completion_doctor", list)

    from dotcli.web.app import create_app

    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )
    response = client.get("/diagnostics")

    assert response.status_code == 200
    assert "Diagnostics reported warnings" in response.text
    assert "missing zsh plugin" in response.text


def test_diagnostics_route_keeps_info_only_findings_out_of_warning_banner(monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setattr("dotcli.web.state.get_host", lambda: "termux")
    monkeypatch.setattr(
        "dotcli.web.state.zsh_service.zsh_doctor", lambda host, context: []
    )
    monkeypatch.setattr(
        "dotcli.web.state.binaries_service.binary_doctor",
        lambda: [
            {
                "name": "rg",
                "asset_kind": "binary",
                "scope": "common",
                "host": "termux",
                "exists": True,
                "completion_status": "missing",
                "git_status": "",
                "problems": ["completion metadata exists but file is missing"],
            }
        ],
    )
    monkeypatch.setattr("dotcli.web.state.completions_service.completion_doctor", list)

    from dotcli.web.app import create_app

    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )
    response = client.get("/diagnostics")

    assert response.status_code == 200
    assert "Diagnostics reported warnings" not in response.text
    assert "rg: completion metadata exists but file is missing" in response.text


def test_operations_route_rejects_missing_csrf(monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setattr("dotcli.web.state._operation_hosts", lambda: ["alpha"])
    monkeypatch.setattr(
        "dotcli.rsync._load_hosts_config",
        lambda: {name: {"ssh_host": name} for name in ["alpha"]},
    )
    monkeypatch.setattr(
        "dotcli.web.state.rsync_service.is_host_online", lambda host: True
    )

    from dotcli.web.app import create_app

    client = TestClient(
        create_app(),
        base_url="http://localhost",
        client=("127.0.0.1", 50000),
        raise_server_exceptions=False,
    )
    response = client.post(
        "/operations/run",
        data={"action": "rsync-sync", "hosts": "alpha", "dry_run": "1"},
    )

    assert response.status_code == 400
    assert "CSRF token validation failed" in response.text
    assert "Reload the page" in response.text


def test_operations_route_renders_failure_summary(monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setattr("dotcli.web.state._operation_hosts", lambda: ["alpha"])
    monkeypatch.setattr(
        "dotcli.rsync._load_hosts_config",
        lambda: {name: {"ssh_host": name} for name in ["alpha"]},
    )
    monkeypatch.setattr(
        "dotcli.web.state.rsync_service.is_host_online", lambda host: True
    )
    monkeypatch.setattr(
        "dotcli.web.state._capture_service_call",
        lambda func, *args, **kwargs: (False, "ssh permission denied"),
    )

    from dotcli.web.app import create_app

    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )
    token = client.get("/operations").cookies.get("dotcli_csrf_token")
    response = client.post(
        "/operations/run",
        data={
            "action": "rsync-sync",
            "hosts": "alpha",
            "dry_run": "1",
            "csrf_token": token,
        },
    )

    assert response.status_code == 200
    assert "Operation finished with failures" in response.text
    assert "ssh permission denied" in response.text
    assert "Suggested next steps" in response.text


def test_ensure_localhost_binding_rejects_remote_without_override(monkeypatch):
    monkeypatch.delenv("DOTCLI_WEB_ALLOW_REMOTE", raising=False)

    try:
        ensure_localhost_binding("0.0.0.0")
    except ValidationError as exc:
        assert "localhost only" in str(exc)
    else:
        raise AssertionError("expected localhost-only validation failure")


def test_ensure_localhost_binding_requires_token_for_remote_override(monkeypatch):
    monkeypatch.setenv("DOTCLI_WEB_ALLOW_REMOTE", "1")
    monkeypatch.delenv("DOTCLI_WEB_AUTH_TOKEN", raising=False)

    try:
        ensure_localhost_binding("0.0.0.0")
    except ValidationError as exc:
        assert "DOTCLI_WEB_AUTH_TOKEN" in str(exc)
    else:
        raise AssertionError("expected remote binding to require an auth token")


def test_ensure_localhost_binding_allows_remote_with_override_and_token(monkeypatch):
    monkeypatch.setenv("DOTCLI_WEB_ALLOW_REMOTE", "1")
    monkeypatch.setenv("DOTCLI_WEB_AUTH_TOKEN", "dev-token")
    ensure_localhost_binding("0.0.0.0")


def test_stabilization_auth_covers_reads_and_streams(monkeypatch):
    from fastapi.testclient import TestClient

    from dotcli.web.app import create_app

    monkeypatch.setenv("DOTCLI_WEB_AUTH_TOKEN", "fixture-token")
    with TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    ) as client:
        for path in (
            "/",
            "/operations",
            "/operations/jobs/missing/events",
            "/openapi.json",
        ):
            response = client.get(path)
            assert response.status_code == 401
            assert response.headers["cache-control"] == "no-store"
        assert (
            client.get("/openapi.json", auth=("dotcli", "fixture-token")).status_code
            == 200
        )
        assert (
            client.get(
                "/openapi.json", headers={"Authorization": "Bearer fixture-token"}
            ).status_code
            == 200
        )
        assert (
            client.get(
                "/openapi.json", headers={"X-Dotcli-Web-Token": "fixture-token"}
            ).status_code
            == 200
        )
        monkeypatch.delenv("DOTCLI_WEB_AUTH_TOKEN")
        monkeypatch.setenv("DOTCLI_WEB_ALLOW_REMOTE", "1")
        assert client.get("/openapi.json").status_code == 401
