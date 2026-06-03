from pathlib import Path

from dotcli.tui.services import (
    apply_tui_symlink_plan,
    load_binaries_state,
    load_completions_state,
    load_config_fragments_state,
    load_diagnostics_state,
    load_hosts_state,
    load_tools_state,
    plan_tui_symlinks,
    run_tui_git_action,
    run_tui_rsync_exec,
    run_tui_rsync_sync,
)


def test_load_hosts_state(monkeypatch):
    monkeypatch.setattr("dotcli.tui.services.get_host", lambda: "alpha")
    monkeypatch.setattr(
        "dotcli.tui.services.load_hosts_manifest",
        lambda path, legacy: (Path("hosts.yaml"), {"alpha": {"user": "me", "ip": "1.2.3.4", "enabled": True}}),
    )
    state = load_hosts_state()
    assert state.current_host == "alpha"
    assert state.known_hosts == ["alpha"]
    assert state.rows[0]["ip"] == "1.2.3.4"


def test_load_config_fragments_state(monkeypatch, tmp_path):
    config_path = tmp_path / "dotclirc.yaml"
    fragments_root = tmp_path / "dotclirc"
    (fragments_root / "hosts").mkdir(parents=True)
    (fragments_root / "common.yaml").write_text("{}", encoding="utf-8")
    (fragments_root / "hosts" / "alpha.yaml").write_text("{}", encoding="utf-8")

    monkeypatch.setattr("dotcli.tui.services.get_host", lambda: "alpha")
    monkeypatch.setattr("dotcli.tui.services.config_file", lambda: str(config_path))
    monkeypatch.setattr("dotcli.tui.services.load_dotclirc", lambda path, legacy: {"common": {}, "hosts": {"alpha": {}}})

    state = load_config_fragments_state()
    assert state.current_host == "alpha"
    assert state.common_fragment.endswith("common.yaml")
    assert state.host_fragments == ["alpha.yaml"]


def test_plan_tui_symlinks(monkeypatch, tmp_path):
    monkeypatch.setattr("dotcli.tui.services.get_host", lambda: "alpha")
    monkeypatch.setattr("dotcli.tui.services.config_file", lambda: str(tmp_path / "dotclirc.yaml"))
    monkeypatch.setattr("dotcli.tui.services.legacy_config_files", lambda: [])
    monkeypatch.setattr("dotcli.tui.services.load_symlink_config", lambda path, legacy: {"hosts": {"alpha": {}}})
    monkeypatch.setattr(
        "dotcli.tui.services.resolve_target_hosts",
        lambda config, host, all_hosts, hosts, current_host: [current_host],
    )

    class Spec:
        def __init__(self):
            self.source = tmp_path / "src"
            self.target = tmp_path / "dst"

    monkeypatch.setattr("dotcli.tui.services.plan_symlinks", lambda config, target_hosts, dotfiles_dir, home_dir: {"alpha": [Spec()]})
    state, plan = plan_tui_symlinks(home_dir=tmp_path, dotfiles_dir=tmp_path)
    assert state.selected_hosts == ["alpha"]
    assert state.total_links == 1
    assert plan["alpha"]


def test_apply_tui_symlink_plan(monkeypatch):
    monkeypatch.setattr(
        "dotcli.tui.services.apply_symlink_plan",
        lambda plan, tracking_base, dry_run, force: {"created": [{"x": 1}], "skipped": [], "errors": []},
    )
    result = apply_tui_symlink_plan({"alpha": [object()]}, dry_run=True, force=False)
    assert result.selected_hosts == ["alpha"]
    assert result.created == 1
    assert result.dry_run is True


def test_load_binaries_state(monkeypatch):
    monkeypatch.setattr(
        "dotcli.tui.services.binaries_service.binary_rows",
        lambda: [{"name": "rg", "enabled": True}, {"name": "fd", "enabled": False}],
    )
    monkeypatch.setattr("dotcli.tui.services.binaries_service.binary_tags", lambda: {"search", "cli"})
    state = load_binaries_state()
    assert state.total == 2
    assert state.enabled == 1
    assert state.tags == ["cli", "search"]


def test_load_completions_state(monkeypatch):
    monkeypatch.setattr(
        "dotcli.tui.services.completions_service.completion_rows",
        lambda: [{"name": "_rg", "enabled": "yes"}, {"name": "_fd", "enabled": "no"}],
    )
    monkeypatch.setattr("dotcli.tui.services.completions_service.completion_names", lambda: {"_rg", "_fd"})
    state = load_completions_state()
    assert state.total == 2
    assert state.enabled == 1
    assert state.names == ["_fd", "_rg"]


def test_load_diagnostics_state(monkeypatch):
    monkeypatch.setattr("dotcli.tui.services.zsh_service.zsh_doctor", lambda host, context: ["zsh issue"])
    monkeypatch.setattr("dotcli.tui.services.binaries_service.binary_doctor", lambda: ["bin issue"])
    monkeypatch.setattr("dotcli.tui.services.completions_service.completion_doctor", lambda: [])
    state = load_diagnostics_state()
    assert state.messages == ["zsh issue", "bin issue"]



def test_run_tui_rsync_sync(monkeypatch):
    called = {}
    monkeypatch.setattr("dotcli.tui.services.rsync_service.rsync_sync", lambda host, dry_run=False, verbose=False: called.setdefault("args", (host, dry_run, verbose)))
    result = run_tui_rsync_sync("alpha", dry_run=True)
    assert result.action == "rsync.sync"
    assert "alpha" in result.summary
    assert called["args"] == ("alpha", True, False)


def test_run_tui_rsync_exec(monkeypatch):
    called = {}
    monkeypatch.setattr("dotcli.tui.services.rsync_service.rsync_exec", lambda host, command, dry_run=False, verbose=False: called.setdefault("args", (host, command, dry_run, verbose)))
    result = run_tui_rsync_exec("alpha", ["echo", "hi"])
    assert result.action == "rsync.exec"
    assert called["args"] == ("alpha", ["echo", "hi"], False, False)


def test_run_tui_git_action(monkeypatch):
    called = {}
    monkeypatch.setattr("dotcli.tui.services.git_service.git_status", lambda dry_run=False, verbose=False: called.setdefault("status", (dry_run, verbose)))
    result = run_tui_git_action("status", dry_run=True)
    assert result.action == "git.status"
    assert called["status"] == (True, False)


def test_load_shell_assets_state(monkeypatch):
    monkeypatch.setattr("dotcli.tui.services.shell_assets_service.alias_rows", lambda host, context: [{"name": "ll", "enabled": True, "scope": "common"}])
    monkeypatch.setattr("dotcli.tui.services.shell_assets_service.env_rows", lambda host, context: [{"name": "PATH", "enabled": True, "scope": "common"}])
    monkeypatch.setattr("dotcli.tui.services.shell_assets_service.function_rows", lambda host, context: [{"name": "mkcd", "enabled": False, "scope": "host"}])
    monkeypatch.setattr("dotcli.tui.services.shell_assets_service.alias_doctor", lambda host, context: ["alias ok"])
    monkeypatch.setattr("dotcli.tui.services.shell_assets_service.env_doctor", lambda host, context: [])
    monkeypatch.setattr("dotcli.tui.services.shell_assets_service.function_doctor", lambda host, context: ["function warning"])
    state = __import__("dotcli.tui.services", fromlist=["load_shell_assets_state"]).load_shell_assets_state("alpha", "dev")
    assert state.current_host == "alpha"
    assert state.aliases[0]["name"] == "ll"
    assert "function warning" in state.diagnostics


def test_load_zsh_state(monkeypatch):
    monkeypatch.setattr("dotcli.tui.services.zsh_service.source_rows", lambda host, context: [{"logical_name": "00-base", "phase": "init", "enabled": True}])
    monkeypatch.setattr("dotcli.tui.services.zsh_service.zsh_files", lambda host, context: ["00-base.zsh"])
    monkeypatch.setattr("dotcli.tui.services.zsh_service.zsh_doctor", lambda host, context: ["ok"])
    monkeypatch.setattr("dotcli.tui.services.zsh_service.startup_doctor", lambda host, context: ["startup ok"])
    state = __import__("dotcli.tui.services", fromlist=["load_zsh_state"]).load_zsh_state("alpha", "dev")
    assert state.current_host == "alpha"
    assert state.sources[0]["logical_name"] == "00-base"
    assert "startup ok" in state.diagnostics


def test_shell_asset_and_zsh_actions(monkeypatch):
    calls = []
    monkeypatch.setattr("dotcli.tui.services.shell_assets_service.set_shell_asset_enabled", lambda kind, key, enabled: calls.append(("asset", kind, key, enabled)))
    monkeypatch.setattr("dotcli.tui.services.zsh_service.set_mode", lambda mode: calls.append(("mode", mode)))
    monkeypatch.setattr("dotcli.tui.services.zsh_service.set_plugin_enabled", lambda name, enabled: calls.append(("plugin", name, enabled)))
    monkeypatch.setattr("dotcli.tui.services.zsh_service.normalize_sources", lambda write_filename_prefixes=False: [1, 2])

    mod = __import__("dotcli.tui.services", fromlist=["set_tui_shell_asset_enabled", "set_tui_zsh_mode", "set_tui_plugin_enabled", "normalize_tui_zsh_sources"])
    asset_result = mod.set_tui_shell_asset_enabled("alias", "ll", True, host="alpha", context="dev")
    mode_result = mod.set_tui_zsh_mode("full", host="alpha", context="dev")
    plugin_result = mod.set_tui_plugin_enabled("fzf-tab", False, host="alpha", context="dev")
    normalize_result = mod.normalize_tui_zsh_sources(write_filename_prefixes=True, host="alpha", context="dev")

    assert asset_result.action == "alias.set-enabled"
    assert mode_result.summary == "zsh mode set to full"
    assert plugin_result.summary == "plugin fzf-tab disabled"
    assert "normalized 2" in normalize_result.summary
    assert ("asset", "alias", "ll", True) in calls



def test_load_diagnostics_state_falls_back_to_default_message(monkeypatch):
    monkeypatch.setattr("dotcli.tui.services.zsh_service.zsh_doctor", lambda host, context: [])
    monkeypatch.setattr("dotcli.tui.services.binaries_service.binary_doctor", lambda: [])
    monkeypatch.setattr("dotcli.tui.services.completions_service.completion_doctor", lambda: [])
    state = load_diagnostics_state()
    assert state.messages == ["No diagnostics reported by shared services."]


def test_load_tools_state(monkeypatch):
    monkeypatch.setattr("dotcli.tui.services.zsh_service.tool_rows", lambda host, context: [{"name": "fzf", "enabled": True, "phase": "completion", "order": 70}])
    monkeypatch.setattr("dotcli.tui.services.zsh_service.tool_doctor", lambda name, host, context: [{"name": "fzf", "available": True, "active_for_host": True, "phase": "completion", "order": 70, "problems": []}])
    state = load_tools_state("alpha", "login")
    assert state.current_host == "alpha"
    assert state.context == "login"
    assert state.rows[0]["name"] == "fzf"
    assert state.diagnostics[0]["name"] == "fzf"
