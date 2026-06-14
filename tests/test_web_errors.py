
from dotcli.errors import ExternalServiceError, ValidationError
from dotcli.web.errors import build_error_state


def test_build_error_state_adds_remediation_for_common_cases():
    state = build_error_state(
        ValidationError("host is missing"),
        path="/operations/run",
    )

    assert state.status_code == 400
    assert state.title == "Request needs attention"
    assert any("host" in step.lower() for step in state.remediation)
    assert any("dry-run" in step.lower() for step in state.remediation)


def test_global_exception_handler_renders_friendly_error_page(monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        "dotcli.web.state.load_hosts_state",
        lambda *args, **kwargs: (_ for _ in ()).throw(ExternalServiceError("git failed")),
    )

    from dotcli.web.app import create_app

    client = TestClient(create_app(), raise_server_exceptions=False)
    response = client.get("/hosts")

    assert response.status_code == 502
    assert "External command failed" in response.text
    assert "git failed" in response.text
    assert "Suggested next steps" in response.text


def test_inline_state_error_uses_consistent_error_summary(monkeypatch):
    from dataclasses import replace
    from fastapi.testclient import TestClient

    from dotcli.web.state import SymlinksPageState

    monkeypatch.setattr(
        "dotcli.web.state.load_symlinks_state",
        lambda host=None, all_hosts=False: SymlinksPageState(
            current_host="termux",
            available_hosts=["termux"],
            selected_hosts=[],
            rows=[],
            total_links=0,
            summary="No plan available.",
            error="host config is invalid",
            apply_summary=None,
        ),
    )

    from dotcli.web.app import create_app

    client = TestClient(create_app())
    response = client.get("/symlinks")

    assert response.status_code == 200
    assert "Needs attention" in response.text
    assert "What happened" in response.text
    assert "Suggested next steps" in response.text
    assert "host config is invalid" in response.text
