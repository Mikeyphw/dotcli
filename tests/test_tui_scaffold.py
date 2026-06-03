from pathlib import Path

from mikomn_tui.base.app import BaseTuiApp
from mikomn_tui.base.app_shell import BaseShellTuiApp
from mikomn_tui.base.widgets import HeaderIcon, HeaderIconSelected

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
    build_tools_model,
    build_zsh_model,
    create_app,
    detect_tui_runtime,
)
from dotcli.tui.services import build_dashboard_cards, load_dashboard_state, load_tools_state
from dotcli.tui.shell import DotCliTuiApp, build_page_specs, registered_page_routes, registered_pages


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
        "dotcli.tui.services.load_tools_state",
        lambda host=None, context=None: type(
            "ToolsState",
            (),
            {
                "current_host": host or "alpha",
                "context": context or "default",
                "rows": [{"name": "fzf", "enabled": "True", "phase": "completion"}],
                "diagnostics": [{"name": "fzf", "problems": []}],
            },
        )(),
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
    monkeypatch.setattr(
        "dotcli.tui.app.load_tools_state",
        lambda host=None, context=None: type(
            "ToolsState",
            (),
            {
                "current_host": host or "alpha",
                "context": context or "default",
                "rows": [{"name": "fzf", "enabled": "True", "phase": "completion"}],
                "diagnostics": [{"name": "fzf", "problems": []}],
            },
        )(),
    )


def test_detect_tui_runtime_without_optional_deps(monkeypatch):
    monkeypatch.setattr("dotcli.tui.app.find_spec", lambda _name: None)
    monkeypatch.setattr("dotcli.tui.app._install_mikomn_source_path", lambda: None)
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


def test_dotcli_tui_header_is_minimal():
    assert DotCliTuiApp.SUB_TITLE == ""


def test_mikomn_shell_contract_uses_shell_specific_classes():
    header_sidebar_text = Path("/home/mike/Documents/python_scripts/modules/mikomn/src/mikomn_tui/base/layouts/header_sidebar.py").read_text()
    shell_text = Path("/home/mike/Documents/python_scripts/modules/mikomn/src/mikomn_tui/base/screens/sidebar_shell.py").read_text()
    shell_css_text = Path("/home/mike/Documents/python_scripts/modules/mikomn/src/mikomn_tui/base/css/auto/screens/sidebar_shell.tcss").read_text()
    assert "shell-header" in header_sidebar_text
    assert "shell-sidebar" in header_sidebar_text
    assert "shell-body" in header_sidebar_text
    assert "ActiveContentSwitcher" in shell_text
    assert "shell-content-switcher" in shell_text
    assert ".screen-shell .shell-screen .shell-sidebar" in shell_css_text
    assert ".screen-shell.sidebar-collapsed .shell-screen .shell-sidebar" in shell_css_text
    assert ".screen-shell.compact .shell-screen .shell-sidebar" in shell_css_text
    assert ".screen-shell.compact.sidebar-force-expanded .shell-screen .shell-sidebar" in shell_css_text


def test_toggle_sidebar_action_flips_app_classes_and_notifies_layout():
    class _Probe:
        def __init__(self, classes=None):
            self.classes = set(classes or [])
            self.notified = 0

        def has_class(self, name):
            return name in self.classes

        def toggle_class(self, name):
            if name in self.classes:
                self.classes.remove(name)
            else:
                self.classes.add(name)

        def query(self, _widget_type):
            return []

        def _refresh_sidebars(self):
            return None

        def _notify_layout_mode_changed(self):
            self.notified += 1

    probe = _Probe()
    BaseTuiApp.action_toggle_sidebar(probe)
    assert "sidebar-collapsed" in probe.classes
    assert probe.notified == 1

    BaseTuiApp.action_toggle_sidebar(probe)
    assert "sidebar-collapsed" not in probe.classes
    assert probe.notified == 2

    compact_probe = _Probe(classes={"compact"})
    BaseTuiApp.action_toggle_sidebar(compact_probe)
    assert "sidebar-force-expanded" in compact_probe.classes
    assert compact_probe.notified == 1


def test_header_icon_toggle_routes_through_base_shell_handler():
    class _Probe:
        def __init__(self):
            self.toggled = 0
            self.nav = type("Nav", (), {"goto": lambda self, route: route})()

        def action_toggle_sidebar(self):
            self.toggled += 1

    probe = _Probe()
    BaseShellTuiApp.on_header_icon_selected(probe, HeaderIconSelected(HeaderIcon(id="sidebar", icon="☰", action="toggle_sidebar")))
    assert probe.toggled == 1


def test_create_app_contains_bootstrap_and_phase4_pages(monkeypatch):
    _patch_dashboard_dependencies(monkeypatch)
    app_state = create_app()
    assert "bootstrap" in app_state
    assert "dashboard" in app_state
    assert "hosts" in app_state
    assert "config_fragments" in app_state
    assert "tools" in app_state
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
        "tools",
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
        "recent_actions": ["one"],
    }
    cards = build_dashboard_cards(state)
    assert len(cards) == 5
    first = cards[0]
    if isinstance(first, dict):
        assert first["title"] == "Host"
    else:
        assert first.title == "Host"
    last = cards[-1]
    if isinstance(last, dict):
        assert last["title"] == "Recent Ops"
    else:
        assert last.title == "Recent Ops"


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


def test_build_tools_model_from_state(monkeypatch):
    monkeypatch.setattr(
        "dotcli.tui.app.load_tools_state",
        lambda host=None, context=None: type(
            "ToolsState",
            (),
            {
                "current_host": host or "alpha",
                "context": context or "default",
                "rows": [{"name": "fzf", "enabled": "True"}],
                "diagnostics": [{"name": "fzf", "problems": []}],
            },
        )(),
    )
    model = build_tools_model("alpha", "dev")
    assert model.title == "Tools"
    assert model.current_host == "alpha"
    assert model.context == "dev"
    assert model.rows[0]["name"] == "fzf"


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
