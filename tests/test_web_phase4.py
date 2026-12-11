from dotcli.web.app import create_app
from dotcli.web.state import (
    load_operations_state,
    load_tools_state,
    run_operation_action,
)


def test_phase4_state_loaders_return_rows():
    tools = load_tools_state()
    operations = load_operations_state()
    assert isinstance(tools.rows, list)
    assert isinstance(operations.hosts, list)
    assert operations.git_available is True


def test_phase4_routes_render():
    from fastapi.testclient import TestClient

    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )
    for path, expected in [
        ("/tools", "Tool rows"),
        ("/operations", "Run operation"),
    ]:
        response = client.get(path)
        assert response.status_code == 200
        assert expected in response.text


def test_run_operation_action_supports_multi_host(monkeypatch):
    monkeypatch.setattr("dotcli.web.state.get_host", lambda: "termux")
    monkeypatch.setattr("dotcli.web.state._operation_hosts", lambda: ["alpha", "beta"])
    monkeypatch.setattr(
        "dotcli.rsync._load_hosts_config",
        lambda: {name: {"ssh_host": name} for name in ["alpha", "beta"]},
    )
    monkeypatch.setattr(
        "dotcli.web.state.rsync_service.is_host_online", lambda host: True
    )
    monkeypatch.setattr(
        "dotcli.web.state._capture_service_call",
        lambda func, *args, **kwargs: (True, f"ran {args[0]}"),
    )

    state = run_operation_action(
        "rsync-sync",
        hosts=["alpha", "beta"],
        dry_run=True,
        verbose=False,
    )

    assert state.selected_hosts == ["alpha", "beta"]
    assert state.result is not None
    assert len(state.result.entries) == 2
    assert state.result.scope == "2 hosts"


def test_operations_run_route_renders_structured_result(monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setattr("dotcli.web.state._operation_hosts", lambda: ["alpha", "beta"])
    monkeypatch.setattr(
        "dotcli.rsync._load_hosts_config",
        lambda: {name: {"ssh_host": name} for name in ["alpha", "beta"]},
    )
    monkeypatch.setattr(
        "dotcli.web.state.rsync_service.is_host_online", lambda host: True
    )
    monkeypatch.setattr(
        "dotcli.web.state._capture_service_call",
        lambda func, *args, **kwargs: (True, f"ran {args[0] if args else 'local'}"),
    )

    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )
    client.get("/operations")
    token = client.cookies.get("dotcli_csrf_token")
    response = client.post(
        "/operations/run",
        data={
            "action": "rsync-sync",
            "hosts": ["alpha", "beta"],
            "dry_run": "1",
            "csrf_token": token,
        },
    )
    assert response.status_code == 200
    assert "Result" in response.text
    assert "alpha" in response.text
    assert "beta" in response.text
