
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


def test_phase3_routes_render():
    from fastapi.testclient import TestClient

    client = TestClient(create_app())
    for path, expected in [
        ("/zsh", "Startup plan"),
        ("/shell-assets", "Shell Assets"),
        ("/binaries", "Binary rows"),
        ("/completions", "Completion rows"),
    ]:
        response = client.get(path)
        assert response.status_code == 200
        assert expected in response.text
