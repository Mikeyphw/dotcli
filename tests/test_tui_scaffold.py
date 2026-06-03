from dotcli.tui.app import (
    build_binaries_model,
    build_completions_model,
    build_config_fragments_model,
    build_dashboard_model,
    build_diagnostics_model,
    build_hosts_model,
    build_operations_model,
    build_shell_assets_model,
    build_symlinks_model,
    build_zsh_model,
    create_app,
    detect_tui_runtime,
)
from dotcli.tui.services import build_dashboard_cards, load_dashboard_state
from dotcli.tui.shell import build_page_specs, registered_page_routes, registered_pages


def _patch_dashboard_dependencies(monkeypatch):
    monkeypatch.setattr(
        "dotcli.tui.services.load_hosts_state",
        lambda host=None: type("HostsState", (), {"current_host": "alpha", "known_hosts": ["alpha"], "rows": []})(),
    )
    monkeypatch.setattr(
        "dotcli.tui.services.load_config_fragments_state",
        lambda host=None: type("ConfigState", (), {"current_host": host or "alpha", "common_fragment": "/tmp/common.yaml", "host_fragments": ["alpha.yaml"]})(),
    )
    monkeypatch.setattr(
        "dotcli.tui.services.plan_tui_symlinks",
        lambda **kwargs: (
            type("SymlinkState", (), {"current_host": "alpha", "summary": "1 host(s), 0 planned symlink(s)", "selected_hosts": ["alpha"], "total_links": 0})(),
            {},
        ),
    )
    monkeypatch.setattr(
        "dotcli.tui.services.load_binaries_state",
        lambda: type("BinariesState", (), {"total": 2, "enabled": 1, "rows": [], "tags": ["core"]})(),
    )
    monkeypatch.setattr(
        "dotcli.tui.services.load_completions_state",
        lambda: type("CompletionsState", (), {"total": 3, "enabled": 2, "rows": [], "names": ["git"]})(),
    )
    monkeypatch.setattr(
        "dotcli.tui.services.load_diagnostics_state",
        lambda host=None, context=None: type("DiagnosticsState", (), {"messages": ["diag"]})(),
    )
    monkeypatch.setattr(
        "dotcli.tui.services.load_shell_assets_state",
        lambda host=None, context=None: type("ShellAssetsState", (), {"current_host": host or "alpha", "context": context or "default", "aliases": [], "env": [], "functions": [], "diagnostics": []})(),
    )
    monkeypatch.setattr(
        "dotcli.tui.services.load_zsh_state",
        lambda host=None, context=None: type("ZshState", (), {"current_host": host or "alpha", "context": context or "default", "sources": [], "files": [], "diagnostics": []})(),
    )
    monkeypatch.setattr(
        "dotcli.tui.services.load_operations_state",
        lambda host=None: type("OperationsState", (), {"current_host": host or "alpha", "recent_actions": [], "rsync_available": True, "git_available": True})(),
    )
    monkeypatch.setattr(
        "dotcli.tui.app.load_dashboard_state",
        lambda host=None, context=None: load_dashboard_state(host, context),
    )
    monkeypatch.setattr(
        "dotcli.tui.app.load_config_fragments_state",
        lambda host=None: type("ConfigState", (), {"current_host": host or "alpha", "common_fragment": "/tmp/common.yaml", "host_fragments": ["alpha.yaml"]})(),
    )
    monkeypatch.setattr(
        "dotcli.tui.app.load_binaries_state",
        lambda: type("BinariesState", (), {"total": 2, "enabled": 1, "rows": [], "tags": ["core"]})(),
    )
    monkeypatch.setattr(
        "dotcli.tui.app.load_completions_state",
        lambda: type("CompletionsState", (), {"total": 3, "enabled": 2, "rows": [], "names": ["git"]})(),
    )
    monkeypatch.setattr(
        "dotcli.tui.app.load_shell_assets_state",
        lambda host=None, context=None: type("ShellAssetsState", (), {"current_host": host or "alpha", "context": context or "default", "aliases": [], "env": [], "functions": [], "diagnostics": []})(),
    )
    monkeypatch.setattr(
        "dotcli.tui.app.load_zsh_state",
        lambda host=None, context=None: type("ZshState", (), {"current_host": host or "alpha", "context": context or "default", "sources": [], "files": [], "diagnostics": []})(),
    )
    monkeypatch.setattr(
        "dotcli.tui.app.load_operations_state",
        lambda host=None: type("OperationsState", (), {"current_host": host or "alpha", "recent_actions": [], "rsync_available": True, "git_available": True})(),
    )


def test_detect_tui_runtime_without_optional_deps():
    bootstrap = detect_tui_runtime()
    assert bootstrap.available is False
    assert "mikomn[tui]" in bootstrap.message


def test_dashboard_state_uses_runtime_resolution(monkeypatch):
    _patch_dashboard_dependencies(monkeypatch)
    state = load_dashboard_state()
    assert "host" in state
    assert "context" in state
    assert "dashboard" in state["screens"]


def test_build_dashboard_model(monkeypatch):
    _patch_dashboard_dependencies(monkeypatch)
    model = build_dashboard_model()
    assert model.title == "dotcli"
    assert model.items
    assert "Runtime:" in model.subtitle


def test_create_app_contains_bootstrap_and_phase4_pages(monkeypatch):
    _patch_dashboard_dependencies(monkeypatch)
    app_state = create_app()
    assert "bootstrap" in app_state
    assert "dashboard" in app_state
    assert "hosts" in app_state
    assert "config_fragments" in app_state
    assert "symlinks" in app_state
    assert "binaries" in app_state
    assert "completions" in app_state
    assert "shell_assets" in app_state
    assert "zsh" in app_state
    assert "operations" in app_state
    assert "diagnostics" in app_state
    assert app_state["available_pages"] == [
        "dashboard",
        "hosts",
        "config-fragments",
        "symlinks",
        "binaries",
        "completions",
        "shell-assets",
        "zsh",
        "operations",
        "diagnostics",
    ]


def test_build_dashboard_cards_falls_back_without_mikomn_models():
    state = {
        "host": "test-host",
        "context": "dev",
        "screens": ["dashboard"],
        "diagnostics": ["x"],
    }
    cards = build_dashboard_cards(state)
    assert len(cards) == 4
    first = cards[0]
    if isinstance(first, dict):
        assert first["title"] == "Host"
    else:
        assert first.title == "Host"


def test_build_page_specs_matches_registered_routes():
    specs = build_page_specs()
    routes = registered_page_routes()
    assert routes == [page.route for page in registered_pages()]
    if specs and isinstance(specs[0], dict):
        assert [spec["route"] for spec in specs] == routes
    else:
        assert [spec.route for spec in specs] == routes


def test_build_hosts_model_from_state(monkeypatch):
    _patch_dashboard_dependencies(monkeypatch)
    model = build_hosts_model()
    assert model.title == "Hosts"
    assert model.current_host == "alpha"


def test_build_symlinks_model_from_state(monkeypatch):
    _patch_dashboard_dependencies(monkeypatch)
    model = build_symlinks_model()
    assert model.title == "Symlinks"
    assert model.current_host == "alpha"


def test_build_diagnostics_model_from_state(monkeypatch):
    _patch_dashboard_dependencies(monkeypatch)
    model = build_diagnostics_model()
    assert model.title == "Diagnostics"


def test_build_config_fragments_model(monkeypatch):
    _patch_dashboard_dependencies(monkeypatch)
    model = build_config_fragments_model()
    assert model.title == "Config Fragments"
    assert model.host_fragments == ["alpha.yaml"]


def test_build_binaries_model(monkeypatch):
    _patch_dashboard_dependencies(monkeypatch)
    model = build_binaries_model()
    assert model.title == "Binaries"
    assert model.total == 2


def test_build_completions_model(monkeypatch):
    _patch_dashboard_dependencies(monkeypatch)
    model = build_completions_model()
    assert model.title == "Completions"
    assert model.enabled == 2


def test_build_shell_assets_model(monkeypatch):
    _patch_dashboard_dependencies(monkeypatch)
    model = build_shell_assets_model()
    assert model.title == "Shell Assets"
    assert model.current_host == "alpha"


def test_build_zsh_model(monkeypatch):
    _patch_dashboard_dependencies(monkeypatch)
    model = build_zsh_model()
    assert model.title == "Zsh"
    assert model.context == "default"


def test_build_operations_model(monkeypatch):
    _patch_dashboard_dependencies(monkeypatch)
    model = build_operations_model()
    assert model.title == "Operations"
    assert model.rsync_available is True
