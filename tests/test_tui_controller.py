import pytest

from dotcli.tui.shell import DotCliTuiController


@pytest.fixture(autouse=True)
def _stub_lightweight_tui_state(monkeypatch):
    monkeypatch.setattr(
        "dotcli.tui.shell.load_dashboard_state",
        lambda host=None, context=None: {
            "host": host or "alpha",
            "context": context or "dev",
            "diagnostics": [],
        },
    )
    monkeypatch.setattr(
        "dotcli.tui.shell.load_diagnostics_state",
        lambda host=None, context=None: type("DiagnosticsState", (), {"messages": []})(),
    )
    monkeypatch.setattr(
        "dotcli.tui.shell.load_hosts_state",
        lambda host=None: type("HostsState", (), {"rows": [], "current_host": host or "alpha", "known_hosts": [host or "alpha"]})(),
    )
    monkeypatch.setattr(
        "dotcli.tui.shell.load_config_fragments_state",
        lambda host=None: type("ConfigState", (), {"host_fragments": []})(),
    )
    monkeypatch.setattr(
        "dotcli.tui.shell.load_shell_assets_state",
        lambda host=None, context=None: type("ShellAssetsState", (), {"aliases": [], "env": [], "functions": [], "diagnostics": []})(),
    )
    monkeypatch.setattr(
        "dotcli.tui.shell.load_zsh_state",
        lambda host=None, context=None: type("ZshState", (), {"sources": [], "files": [], "diagnostics": []})(),
    )
    monkeypatch.setattr(
        "dotcli.tui.shell.load_operations_state",
        lambda host=None: type(
            "OperationsState",
            (),
            {"current_host": host or "alpha", "rsync_available": True, "git_available": True, "recent_actions": []},
        )(),
    )


def test_controller_select_host_refreshes_related_state(monkeypatch):
    monkeypatch.setattr(
        "dotcli.tui.shell.load_dashboard_state",
        lambda host=None, context=None: {
            "host": "alpha",
            "context": "dev",
            "hosts_state": object(),
            "config_state": object(),
            "symlink_state": object(),
            "diagnostics": [],
        },
    )
    monkeypatch.setattr(
        "dotcli.tui.shell.plan_tui_symlinks",
        lambda **kwargs: (type("SymlinkState", (), {"summary": "planned", "selected_hosts": ["beta"]})(), {"beta": [object()]}),
    )

    controller = DotCliTuiController()
    selected = controller.select_host("beta")
    assert selected == "beta"
    assert controller.runtime_state["host"] == "beta"
    assert controller.runtime_state["symlink_summary"] == "planned"


def test_controller_apply_symlink_plan_appends_diagnostic(monkeypatch):
    monkeypatch.setattr(
        "dotcli.tui.shell.plan_tui_symlinks",
        lambda **kwargs: (type("SymlinkState", (), {"summary": "planned", "selected_hosts": ["alpha"]})(), {"alpha": [object()]}),
    )
    monkeypatch.setattr(
        "dotcli.tui.shell.apply_tui_symlink_plan",
        lambda plan, dry_run=False, force=False: type(
            "Result",
            (),
            {"created": 1, "skipped": 0, "errors": 0},
        )(),
    )

    controller = DotCliTuiController()
    result = controller.apply_current_symlink_plan(dry_run=True)
    assert result.created == 1
    assert "created=1" in controller.runtime_state["diagnostics"][-1]


def test_controller_refreshes_binaries_completions_and_diagnostics(monkeypatch):
    monkeypatch.setattr("dotcli.tui.shell.load_binaries_state", lambda: type("BinariesState", (), {"total": 2})())
    monkeypatch.setattr("dotcli.tui.shell.load_completions_state", lambda: type("CompletionsState", (), {"total": 3})())
    monkeypatch.setattr(
        "dotcli.tui.shell.load_diagnostics_state",
        lambda host=None, context=None: type("DiagnosticsState", (), {"messages": ["ok"]})(),
    )

    controller = DotCliTuiController()
    binaries = controller.refresh_binaries_page()
    completions = controller.refresh_completions_page()
    diagnostics = controller.refresh_diagnostics_page()
    assert binaries.total == 2
    assert completions.total == 3
    assert diagnostics.messages == ["ok"]
    assert controller.runtime_state["diagnostics"] == ["ok"]


def test_controller_run_rsync_sync_appends_operation(monkeypatch):
    monkeypatch.setattr(
        "dotcli.tui.shell.run_tui_rsync_sync",
        lambda host, dry_run=False, verbose=False: type("Result", (), {"summary": f"sync completed for {host}"})(),
    )

    controller = DotCliTuiController()
    result = controller.run_rsync_sync()
    assert result.summary == "sync completed for alpha"
    assert controller.runtime_state["operations_state"].recent_actions == ["sync completed for alpha"]
    assert controller.runtime_state["diagnostics"][-1] == "sync completed for alpha"


def test_controller_run_git_action_appends_operation(monkeypatch):
    monkeypatch.setattr(
        "dotcli.tui.shell.run_tui_git_action",
        lambda action, dry_run=False, verbose=False, auto_add=False: type("Result", (), {"summary": f"git {action} completed"})(),
    )

    controller = DotCliTuiController()
    result = controller.run_git_action("status")
    assert result.summary == "git status completed"
    assert controller.runtime_state["operations_state"].recent_actions == ["git status completed"]


def test_controller_shell_assets_and_zsh_actions(monkeypatch):
    monkeypatch.setattr("dotcli.tui.shell.set_tui_shell_asset_enabled", lambda kind, key, enabled, host=None, context=None: type("Result", (), {"summary": f"{kind}:{key}:{enabled}"})())
    monkeypatch.setattr("dotcli.tui.shell.set_tui_zsh_mode", lambda mode, host=None, context=None: type("Result", (), {"summary": f"mode:{mode}"})())
    monkeypatch.setattr("dotcli.tui.shell.set_tui_plugin_enabled", lambda plugin, enabled, host=None, context=None: type("Result", (), {"summary": f"plugin:{plugin}:{enabled}"})())
    monkeypatch.setattr("dotcli.tui.shell.normalize_tui_zsh_sources", lambda write_filename_prefixes=False, host=None, context=None: type("Result", (), {"summary": "normalized"})())

    controller = DotCliTuiController()
    asset_result = controller.set_shell_asset_enabled("alias", "ll", True)
    mode_result = controller.set_zsh_mode("full")
    plugin_result = controller.set_plugin_enabled("fzf-tab", False)
    normalize_result = controller.normalize_zsh_sources(write_filename_prefixes=True)

    assert asset_result.summary == "alias:ll:True"
    assert mode_result.summary == "mode:full"
    assert plugin_result.summary == "plugin:fzf-tab:False"
    assert normalize_result.summary == "normalized"
    assert "normalized" in controller.runtime_state["diagnostics"]


def test_controller_select_host_refreshes_shell_assets_and_zsh(monkeypatch):
    monkeypatch.setattr(
        "dotcli.tui.shell.load_dashboard_state",
        lambda host=None, context=None: {
            "host": "alpha",
            "context": "dev",
            "hosts_state": object(),
            "config_state": object(),
            "shell_assets_state": object(),
            "zsh_state": object(),
            "operations_state": type("Ops", (), {"recent_actions": []})(),
            "diagnostics": [],
        },
    )
    monkeypatch.setattr(
        "dotcli.tui.shell.plan_tui_symlinks",
        lambda **kwargs: (type("SymlinkState", (), {"summary": "planned", "selected_hosts": ["beta"]})(), {"beta": [object()]}),
    )

    controller = DotCliTuiController()
    selected = controller.select_host("beta")
    assert selected == "beta"
    assert controller.runtime_state["host"] == "beta"


def test_controller_confirmation_flow_for_rsync_sync(monkeypatch):
    calls = []
    monkeypatch.setattr(
        "dotcli.tui.shell.run_tui_rsync_sync",
        lambda host, dry_run=False, verbose=False: calls.append((host, dry_run, verbose)) or type(
            "Result",
            (),
            {"summary": f"sync completed for {host}"},
        )(),
    )

    controller = DotCliTuiController()
    pending = controller.request_rsync_sync(dry_run=True)
    assert pending["action"] == "rsync.sync"
    result = controller.confirm_pending_action()
    assert calls == [("alpha", True, False)]
    assert "sync completed" in result.summary
    assert controller.runtime_state["pending_confirmation"] is None


def test_controller_cancel_pending_action():
    controller = DotCliTuiController()
    controller.request_git_action("status")
    cancelled = controller.cancel_pending_action()
    assert cancelled["action"] == "git.action"
    assert controller.runtime_state["pending_confirmation"] is None
    assert "cancelled" in controller.runtime_state["diagnostics"][-1]


def test_controller_diagnostics_can_be_dismissed_and_cleared():
    controller = DotCliTuiController(host="alpha", context="dev")
    controller.runtime_state["diagnostics"] = ["one", "two"]
    removed = controller.dismiss_diagnostic()
    assert removed == "two"
    assert controller.runtime_state["diagnostics"] == ["one"]
    previous = controller.clear_diagnostics()
    assert previous == ["one"]
    assert controller.runtime_state["diagnostics"] == []


def test_controller_builds_phase4_screen_models(monkeypatch):
    monkeypatch.setattr(
        "dotcli.tui.shell.load_dashboard_state",
        lambda host=None, context=None: {
            "host": "alpha",
            "context": "dev",
            "diagnostics": ["diag"],
            "hosts_state": type("HostsState", (), {"current_host": "alpha", "known_hosts": ["alpha"], "rows": [{"host": "alpha", "user": "me", "ip": "1.2.3.4", "enabled": "True"}]})(),
            "symlink_state": type("SymlinkState", (), {"current_host": "alpha", "summary": "planned", "selected_hosts": ["alpha"], "total_links": 1})(),
            "diagnostics_state": type("DiagnosticsState", (), {"messages": ["diag"]})(),
        },
    )

    controller = DotCliTuiController()
    hosts_model = controller.build_hosts_screen_model()
    symlinks_model = controller.build_symlinks_screen_model()
    diagnostics_model = controller.build_diagnostics_screen_model()

    assert hosts_model.current_host == "alpha"
    assert symlinks_model.has_plan is True
    assert diagnostics_model.count == 1


def test_controller_request_apply_then_confirm_executes_symlink_mutation(monkeypatch):
    monkeypatch.setattr(
        "dotcli.tui.shell.plan_tui_symlinks",
        lambda **kwargs: (
            type("SymlinkState", (), {"summary": "planned", "selected_hosts": ["alpha"], "total_links": 1, "current_host": "alpha"})(),
            {"alpha": [object()]},
        ),
    )
    calls = []
    monkeypatch.setattr(
        "dotcli.tui.shell.apply_tui_symlink_plan",
        lambda plan, dry_run=False, force=False: calls.append((plan, dry_run, force)) or type(
            "Result",
            (),
            {"created": 1, "skipped": 0, "errors": 0},
        )(),
    )

    controller = DotCliTuiController()
    pending = controller.request_apply_symlink_plan(dry_run=True, force=True)
    result = controller.confirm_pending_action()

    assert pending["action"] == "symlinks.apply"
    assert calls and calls[0][1:] == (True, True)
    assert result.created == 1
    assert controller.runtime_state["pending_confirmation"] is None
    assert "created=1" in controller.runtime_state["diagnostics"][-1]


def test_controller_confirm_pending_action_records_service_error(monkeypatch):
    monkeypatch.setattr(
        "dotcli.tui.shell.plan_tui_symlinks",
        lambda **kwargs: (
            type("SymlinkState", (), {"summary": "planned", "selected_hosts": ["alpha"], "total_links": 1, "current_host": "alpha"})(),
            {"alpha": [object()]},
        ),
    )
    monkeypatch.setattr(
        "dotcli.tui.shell.apply_tui_symlink_plan",
        lambda plan, dry_run=False, force=False: (_ for _ in ()).throw(RuntimeError("boom")),
    )

    controller = DotCliTuiController()
    controller.request_apply_symlink_plan()
    result = controller.confirm_pending_action()

    assert result is None
    assert controller.runtime_state["pending_confirmation"] is None
    assert controller.runtime_state["diagnostics"][-1] == "error: boom"
