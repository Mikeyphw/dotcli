from dotcli.web.app import create_app
from dotcli.web.state import (
    load_binaries_state,
    load_completions_state,
    load_shell_assets_state,
    load_zsh_state,
)


def test_phase3_state_loaders_return_rows():
    assert load_zsh_state().current_host
    assert isinstance(load_shell_assets_state().families, list)
    assert isinstance(load_binaries_state().rows, list)
    assert isinstance(load_completions_state().rows, list)


def test_phase3_routes_render(monkeypatch):
    from fastapi.testclient import TestClient

    from dotcli.web.state import ZshPageState

    monkeypatch.setattr(
        "dotcli.web.state.load_zsh_state",
        lambda host=None, context=None: ZshPageState(
            current_host=host or "test-host",
            context=context or "default",
            rendered_files=[("current.zsh", "# generated")],
            source_rows=[],
            tools=[],
            diagnostics=[],
        ),
    )
    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )
    for path, expected in [
        ("/zsh", "Startup plan"),
        ("/shell-assets", "Shell Assets"),
        ("/binaries", "Binary rows"),
        ("/completions", "Completion rows"),
    ]:
        response = client.get(path)
        assert response.status_code == 200
        assert expected in response.text
