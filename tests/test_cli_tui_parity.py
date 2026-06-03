from argparse import Namespace
from pathlib import Path

from rich.console import Console

from dotcli.cli.assets import (
    load_cli_config_fragments_state,
    load_cli_diagnostics_state,
    load_cli_operations_state,
    load_cli_shell_assets_state,
    load_cli_tools_state,
    load_cli_zsh_state,
    normalize_cli_zsh_sources,
    run_cli_git_action,
    run_cli_rsync_exec,
    run_cli_rsync_sync,
    set_cli_plugin_enabled,
    set_cli_shell_asset_enabled,
    set_cli_zsh_mode,
)
from dotcli.cli.dispatch import handle_host_command
from dotcli.cli.symlinks import apply_cli_symlink_plan, plan_cli_symlinks
from dotcli.tui.services import (
    apply_tui_symlink_plan,
    load_config_fragments_state,
    load_diagnostics_state,
    load_hosts_state,
    load_operations_state,
    load_shell_assets_state,
    load_tools_state,
    load_zsh_state,
    normalize_tui_zsh_sources,
    plan_tui_symlinks,
    run_tui_git_action,
    run_tui_rsync_exec,
    run_tui_rsync_sync,
    set_tui_plugin_enabled,
    set_tui_shell_asset_enabled,
    set_tui_zsh_mode,
)


def test_cli_and_tui_hosts_use_the_same_manifest_shape(monkeypatch):
    hosts_data = {
        "alpha": {"user": "mike", "ip": "1.2.3.4", "enabled": True, "port": 22, "home": "/home/mike"},
        "beta": {"user": "sam", "ip": "5.6.7.8", "enabled": False, "port": 2222, "home": "/srv/sam"},
    }
    calls = []

    def fake_load_hosts_manifest(path, legacy_paths=None):
        calls.append((Path(path).name, tuple(Path(item).name for item in (legacy_paths or []))))
        return Path(path), hosts_data

    monkeypatch.setattr("dotcli.cli.dispatch.load_hosts_manifest", fake_load_hosts_manifest)
    monkeypatch.setattr("dotcli.tui.services.load_hosts_manifest", fake_load_hosts_manifest)
    monkeypatch.setattr("dotcli.tui.services.hosts_file", lambda: "/tmp/hosts.yaml")
    monkeypatch.setattr("dotcli.tui.services.legacy_hosts_files", lambda: ["/tmp/hosts.legacy.yaml"])
    monkeypatch.setattr("dotcli.tui.services.get_host", lambda: "alpha")

    rendered = []
    monkeypatch.setattr("dotcli.cli.dispatch.render_registered_hosts", lambda console, data: rendered.append(data))

    exit_code = handle_host_command(
        Namespace(host_command="list"),
        console=Console(record=True),
        parser=type("Parser", (), {"print_help": lambda self: None})(),
        get_current_host=lambda: "alpha",
        load_dotclirc_manifest=lambda: (Path("/tmp/config.yaml"), {}),
        ensure_dotclirc_host_block=lambda config, host_name: None,
        open_in_editor=lambda *args, **kwargs: None,
        dotfiles_dir=Path("/tmp/dotfiles"),
        hosts_manifest_path=Path("/tmp/hosts.yaml"),
        legacy_hosts_paths=[Path("/tmp/hosts.legacy.yaml")],
    )
    state = load_hosts_state()

    assert exit_code is None
    assert rendered == [hosts_data]
    assert [row["host"] for row in state.rows] == ["alpha", "beta"]
    assert state.rows[0]["user"] == "mike"
    assert state.rows[1]["enabled"] == "no"
    assert len(calls) == 2


def test_cli_and_tui_symlink_plan_and_apply_share_service_results(monkeypatch, tmp_path):
    spec = lambda source, target: type("Spec", (), {"source": source, "target": target})()
    plan = {
        "alpha": [spec(Path("/dotfiles/a"), Path("/home/.a")), spec(Path("/dotfiles/b"), Path("/home/.b"))],
        "beta": [spec(Path("/dotfiles/c"), Path("/home/.c"))],
    }
    config = {"hosts": {"alpha": {}, "beta": {}}}

    monkeypatch.setattr("dotcli.cli.symlinks.get_host", lambda: "alpha")
    monkeypatch.setattr("dotcli.cli.symlinks.config_file", lambda: str(tmp_path / "dotclirc.yaml"))
    monkeypatch.setattr("dotcli.cli.symlinks.legacy_config_files", lambda: [])
    monkeypatch.setattr("dotcli.tui.services.get_host", lambda: "alpha")
    monkeypatch.setattr("dotcli.tui.services.config_file", lambda: str(tmp_path / "dotclirc.yaml"))
    monkeypatch.setattr("dotcli.tui.services.legacy_config_files", lambda: [])

    monkeypatch.setattr("dotcli.cli.symlinks.load_symlink_config", lambda path, legacy_paths: config)
    monkeypatch.setattr("dotcli.tui.services.load_symlink_config", lambda path, legacy_paths: config)
    monkeypatch.setattr(
        "dotcli.cli.symlinks.resolve_target_hosts",
        lambda config, host, all_hosts, hosts, current_host: ["alpha", "beta"],
    )
    monkeypatch.setattr(
        "dotcli.tui.services.resolve_target_hosts",
        lambda config, host, all_hosts, hosts, current_host: ["alpha", "beta"],
    )
    monkeypatch.setattr("dotcli.cli.symlinks.plan_symlinks", lambda config, target_hosts, dotfiles_dir, home_dir: plan)
    monkeypatch.setattr("dotcli.tui.services.plan_symlinks", lambda config, target_hosts, dotfiles_dir, home_dir: plan)

    apply_calls = []
    def fake_apply(plan_value, tracking_base, dry_run, force):
        apply_calls.append((sorted(plan_value), Path(tracking_base).name, dry_run, force))
        return {"created": [1], "skipped": [2], "errors": [{"error": "boom"}]}

    monkeypatch.setattr("dotcli.cli.symlinks.apply_symlink_plan", fake_apply)
    monkeypatch.setattr("dotcli.tui.services.apply_symlink_plan", fake_apply)

    cli_summary, cli_plan = plan_cli_symlinks(all_hosts=True)
    tui_state, tui_plan = plan_tui_symlinks(all_hosts=True)
    cli_result = apply_cli_symlink_plan(cli_plan, tracking_base=tmp_path / ".state", dry_run=True, force=True)
    tui_result = apply_tui_symlink_plan(tui_plan, tracking_base=tmp_path / ".state", dry_run=True, force=True)

    assert cli_plan == tui_plan == plan
    assert cli_summary["selected_hosts"] == tui_state.selected_hosts == ["alpha", "beta"]
    assert cli_summary["total_links"] == tui_state.total_links == 3
    assert cli_result["selected_hosts"] == tui_result.selected_hosts == ["alpha", "beta"]
    assert cli_result["created"] == tui_result.created == 1
    assert cli_result["skipped"] == tui_result.skipped == 1
    assert cli_result["errors"] == tui_result.errors == 1
    assert cli_result["dry_run"] is True and tui_result.dry_run is True
    assert len(apply_calls) == 2



def test_cli_and_tui_binaries_state_share_normalized_service_shape(monkeypatch):
    from dotcli.cli.assets import load_cli_binaries_state
    from dotcli.tui.services import load_binaries_state

    rows = [
        {"name": "fd", "enabled": True, "scope": "common"},
        {"name": "rg", "enabled": False, "scope": "host"},
    ]
    tags = {"search", "shell"}

    monkeypatch.setattr("dotcli.cli.assets.binaries_service.binary_rows", lambda: rows)
    monkeypatch.setattr("dotcli.cli.assets.binaries_service.binary_tags", lambda: tags)
    monkeypatch.setattr("dotcli.tui.services.binaries_service.binary_rows", lambda: rows)
    monkeypatch.setattr("dotcli.tui.services.binaries_service.binary_tags", lambda: tags)

    cli_state = load_cli_binaries_state()
    tui_state = load_binaries_state()

    assert cli_state["total"] == tui_state.total == 2
    assert cli_state["enabled"] == tui_state.enabled == 1
    assert cli_state["rows"] == tui_state.rows
    assert cli_state["rows"][0]["enabled"] == "True"
    assert cli_state["tags"] == tui_state.tags == ["search", "shell"]


def test_cli_and_tui_completions_state_share_normalized_service_shape(monkeypatch):
    from dotcli.cli.assets import load_cli_completions_state
    from dotcli.tui.services import load_completions_state

    rows = [
        {"name": "git", "enabled": True, "scope": "common"},
        {"name": "gh", "enabled": "0", "scope": "host"},
    ]
    names = {"git", "gh"}

    monkeypatch.setattr("dotcli.cli.assets.completions_service.completion_rows", lambda: rows)
    monkeypatch.setattr("dotcli.cli.assets.completions_service.completion_names", lambda: names)
    monkeypatch.setattr("dotcli.tui.services.completions_service.completion_rows", lambda: rows)
    monkeypatch.setattr("dotcli.tui.services.completions_service.completion_names", lambda: names)

    cli_state = load_cli_completions_state()
    tui_state = load_completions_state()

    assert cli_state["total"] == tui_state.total == 2
    assert cli_state["enabled"] == tui_state.enabled == 1
    assert cli_state["rows"] == tui_state.rows
    assert cli_state["names"] == tui_state.names == ["gh", "git"]


def test_cli_and_tui_shell_assets_state_share_normalized_service_shape(monkeypatch):
    from dotcli.cli.assets import load_cli_shell_assets_state
    from dotcli.tui.services import load_shell_assets_state

    aliases = [{"name": "ll", "enabled": True, "scope": "common", "extra": "ignore"}]
    env = [{"name": "EDITOR", "enabled": False, "scope": "host"}]
    functions = [{"name": "mkcd", "enabled": True, "scope": "common"}]
    alias_diag = [{"message": "alias ok"}]
    env_diag = ["env warning"]
    fn_diag = [{"message": "function ok"}]

    monkeypatch.setattr("dotcli.cli.assets.shell_assets_service.alias_rows", lambda host, context: aliases)
    monkeypatch.setattr("dotcli.cli.assets.shell_assets_service.env_rows", lambda host, context: env)
    monkeypatch.setattr("dotcli.cli.assets.shell_assets_service.function_rows", lambda host, context: functions)
    monkeypatch.setattr("dotcli.cli.assets.shell_assets_service.alias_doctor", lambda host, context: alias_diag)
    monkeypatch.setattr("dotcli.cli.assets.shell_assets_service.env_doctor", lambda host, context: env_diag)
    monkeypatch.setattr("dotcli.cli.assets.shell_assets_service.function_doctor", lambda host, context: fn_diag)

    monkeypatch.setattr("dotcli.tui.services.resolve_tui_runtime", lambda host, context: {"host": host or "alpha", "context": context or "login"})
    monkeypatch.setattr("dotcli.tui.services.shell_assets_service.alias_rows", lambda host, context: aliases)
    monkeypatch.setattr("dotcli.tui.services.shell_assets_service.env_rows", lambda host, context: env)
    monkeypatch.setattr("dotcli.tui.services.shell_assets_service.function_rows", lambda host, context: functions)
    monkeypatch.setattr("dotcli.tui.services.shell_assets_service.alias_doctor", lambda host, context: alias_diag)
    monkeypatch.setattr("dotcli.tui.services.shell_assets_service.env_doctor", lambda host, context: env_diag)
    monkeypatch.setattr("dotcli.tui.services.shell_assets_service.function_doctor", lambda host, context: fn_diag)

    cli_state = load_cli_shell_assets_state("alpha", "login")
    tui_state = load_shell_assets_state("alpha", "login")

    assert cli_state["current_host"] == tui_state.current_host == "alpha"
    assert cli_state["context"] == tui_state.context == "login"
    assert cli_state["aliases"] == tui_state.aliases == [{"name": "ll", "enabled": "True", "scope": "common"}]
    assert cli_state["env"] == tui_state.env == [{"name": "EDITOR", "enabled": "False", "scope": "host"}]
    assert cli_state["functions"] == tui_state.functions == [{"name": "mkcd", "enabled": "True", "scope": "common"}]
    assert cli_state["diagnostics"] == tui_state.diagnostics == ["{'message': 'alias ok'}", "env warning", "{'message': 'function ok'}"]


def test_cli_and_tui_zsh_state_share_normalized_service_shape(monkeypatch):
    from dotcli.cli.assets import load_cli_zsh_state
    from dotcli.tui.services import load_zsh_state

    sources = [
        {"logical_name": "core", "phase": "10", "enabled": True, "extra": "ignore"},
        {"logical_name": "plugins", "phase": "20", "enabled": False},
    ]
    files = ["/tmp/.zshrc", {"path": "/tmp/.zprofile"}]
    doctor = ["missing plugin"]
    startup_doctor = [{"message": "startup ok"}]

    monkeypatch.setattr("dotcli.cli.assets.zsh_service.source_rows", lambda host, context: sources)
    monkeypatch.setattr("dotcli.cli.assets.zsh_service.zsh_files", lambda host, context: files)
    monkeypatch.setattr("dotcli.cli.assets.zsh_service.zsh_doctor", lambda host, context: doctor)
    monkeypatch.setattr("dotcli.cli.assets.zsh_service.startup_doctor", lambda host, context: startup_doctor)

    monkeypatch.setattr("dotcli.tui.services.resolve_tui_runtime", lambda host, context: {"host": host or "alpha", "context": context or "login"})
    monkeypatch.setattr("dotcli.tui.services.zsh_service.source_rows", lambda host, context: sources)
    monkeypatch.setattr("dotcli.tui.services.zsh_service.zsh_files", lambda host, context: files)
    monkeypatch.setattr("dotcli.tui.services.zsh_service.zsh_doctor", lambda host, context: doctor)
    monkeypatch.setattr("dotcli.tui.services.zsh_service.startup_doctor", lambda host, context: startup_doctor)

    cli_state = load_cli_zsh_state("alpha", "login")
    tui_state = load_zsh_state("alpha", "login")

    assert cli_state["current_host"] == tui_state.current_host == "alpha"
    assert cli_state["context"] == tui_state.context == "login"
    assert cli_state["sources"] == tui_state.sources == [
        {"logical_name": "core", "phase": "10", "enabled": "True"},
        {"logical_name": "plugins", "phase": "20", "enabled": "False"},
    ]
    assert cli_state["files"] == tui_state.files == ["/tmp/.zshrc", "{'path': '/tmp/.zprofile'}"]
    assert cli_state["diagnostics"] == tui_state.diagnostics == ["missing plugin", "{'message': 'startup ok'}"]


def test_cli_and_tui_operations_state_share_base_shape():
    from dotcli.cli.assets import load_cli_operations_state
    from dotcli.tui.services import load_operations_state

    cli_state = load_cli_operations_state("alpha")
    tui_state = load_operations_state("alpha")

    assert cli_state["current_host"] == tui_state.current_host == "alpha"
    assert cli_state["rsync_available"] == tui_state.rsync_available is True
    assert cli_state["git_available"] == tui_state.git_available is True
    assert cli_state["recent_actions"] == tui_state.recent_actions == []


def test_cli_and_tui_tools_state_share_normalized_service_shape(monkeypatch):
    rows = [
        {"name": "fzf", "enabled": True, "phase": "completion", "order": 70},
        {"name": "pyenv", "enabled": False, "phase": "completion", "order": 10},
    ]
    diagnostics = [
        {"name": "fzf", "available": True, "active_for_host": True, "phase": "completion", "order": 70, "problems": []},
        {"name": "pyenv", "available": False, "active_for_host": False, "phase": "completion", "order": 10, "problems": ["missing command: pyenv"]},
    ]

    monkeypatch.setattr("dotcli.cli.assets.zsh_service.tool_rows", lambda host, context: rows)
    monkeypatch.setattr("dotcli.cli.assets.zsh_service.tool_doctor", lambda name, host, context: diagnostics)
    monkeypatch.setattr("dotcli.tui.services.zsh_service.tool_rows", lambda host, context: rows)
    monkeypatch.setattr("dotcli.tui.services.zsh_service.tool_doctor", lambda name, host, context: diagnostics)

    cli_state = load_cli_tools_state("alpha", "login")
    tui_state = load_tools_state("alpha", "login")

    assert cli_state["current_host"] == tui_state.current_host == "alpha"
    assert cli_state["context"] == tui_state.context == "login"
    assert cli_state["rows"] == tui_state.rows
    assert cli_state["diagnostics"] == tui_state.diagnostics


def test_cli_and_tui_rsync_actions_share_operation_results(monkeypatch):
    from dotcli.cli.assets import run_cli_rsync_exec, run_cli_rsync_sync
    from dotcli.tui.services import run_tui_rsync_exec, run_tui_rsync_sync

    calls = []

    def fake_sync(host, dry_run=False, verbose=False):
        calls.append(("sync", host, dry_run, verbose))

    def fake_exec(host, command, dry_run=False, verbose=False):
        calls.append(("exec", host, command, dry_run, verbose))

    monkeypatch.setattr("dotcli.cli.assets.rsync_service.rsync_sync", fake_sync)
    monkeypatch.setattr("dotcli.cli.assets.rsync_service.rsync_exec", fake_exec)
    monkeypatch.setattr("dotcli.tui.services.rsync_service.rsync_sync", fake_sync)
    monkeypatch.setattr("dotcli.tui.services.rsync_service.rsync_exec", fake_exec)

    cli_sync = run_cli_rsync_sync("alpha", dry_run=True, verbose=True)
    tui_sync = run_tui_rsync_sync("alpha", dry_run=True, verbose=True)
    cli_exec = run_cli_rsync_exec("alpha", ["echo", "ok"], dry_run=False, verbose=True)
    tui_exec = run_tui_rsync_exec("alpha", ["echo", "ok"], dry_run=False, verbose=True)

    assert cli_sync == {"action": tui_sync.action, "host": tui_sync.host, "summary": tui_sync.summary}
    assert cli_exec == {"action": tui_exec.action, "host": tui_exec.host, "summary": tui_exec.summary}
    assert calls == [
        ("sync", "alpha", True, True),
        ("sync", "alpha", True, True),
        ("exec", "alpha", ["echo", "ok"], False, True),
        ("exec", "alpha", ["echo", "ok"], False, True),
    ]


def test_cli_and_tui_git_actions_share_operation_results(monkeypatch):
    from dotcli.cli.assets import run_cli_git_action
    from dotcli.tui.services import run_tui_git_action

    calls = []

    def fake_push(*, dry_run=False, verbose=False, auto_add=False):
        calls.append(("push", dry_run, verbose, auto_add))

    def fake_pull(*, dry_run=False, verbose=False):
        calls.append(("pull", dry_run, verbose))

    def fake_status(*, dry_run=False, verbose=False):
        calls.append(("status", dry_run, verbose))

    def fake_resolve(*, dry_run=False, verbose=False):
        calls.append(("resolve", dry_run, verbose))

    monkeypatch.setattr("dotcli.cli.assets.git_service.git_push", fake_push)
    monkeypatch.setattr("dotcli.cli.assets.git_service.git_pull", fake_pull)
    monkeypatch.setattr("dotcli.cli.assets.git_service.git_status", fake_status)
    monkeypatch.setattr("dotcli.cli.assets.git_service.resolve_conflicts", fake_resolve)
    monkeypatch.setattr("dotcli.tui.services.git_service.git_push", fake_push)
    monkeypatch.setattr("dotcli.tui.services.git_service.git_pull", fake_pull)
    monkeypatch.setattr("dotcli.tui.services.git_service.git_status", fake_status)
    monkeypatch.setattr("dotcli.tui.services.git_service.resolve_conflicts", fake_resolve)

    cli_push = run_cli_git_action("push", dry_run=True, verbose=True, auto_add=True)
    tui_push = run_tui_git_action("push", dry_run=True, verbose=True, auto_add=True)
    cli_pull = run_cli_git_action("pull", dry_run=False, verbose=True)
    tui_pull = run_tui_git_action("pull", dry_run=False, verbose=True)
    cli_status = run_cli_git_action("status", dry_run=False, verbose=False)
    tui_status = run_tui_git_action("status", dry_run=False, verbose=False)
    cli_resolve = run_cli_git_action("resolve-conflicts", dry_run=True, verbose=False)
    tui_resolve = run_tui_git_action("resolve-conflicts", dry_run=True, verbose=False)

    assert cli_push == {"action": tui_push.action, "host": tui_push.host, "summary": tui_push.summary}
    assert cli_pull == {"action": tui_pull.action, "host": tui_pull.host, "summary": tui_pull.summary}
    assert cli_status == {"action": tui_status.action, "host": tui_status.host, "summary": tui_status.summary}
    assert cli_resolve == {"action": tui_resolve.action, "host": tui_resolve.host, "summary": tui_resolve.summary}
    assert calls == [
        ("push", True, True, True),
        ("push", True, True, True),
        ("pull", False, True),
        ("pull", False, True),
        ("status", False, False),
        ("status", False, False),
        ("resolve", True, False),
        ("resolve", True, False),
    ]


def test_cli_and_tui_config_fragments_share_fragment_listing(monkeypatch, tmp_path):
    config_path = tmp_path / "dotclirc.yaml"
    fragments_root = tmp_path / "dotclirc"
    hosts_root = fragments_root / "hosts"
    hosts_root.mkdir(parents=True)
    (fragments_root / "common.yaml").write_text("common: true\n")
    (hosts_root / "alpha.yaml").write_text("alpha: true\n")
    (hosts_root / "beta.yaml").write_text("beta: true\n")

    monkeypatch.setattr("dotcli.cli.assets.config_file", lambda: str(config_path))
    monkeypatch.setattr("dotcli.cli.assets.legacy_config_files", lambda: [])
    monkeypatch.setattr("dotcli.cli.assets.load_dotclirc", lambda path, legacy_paths: {"hosts": {}})
    monkeypatch.setattr("dotcli.cli.assets.dotclirc_dir", lambda path: fragments_root)

    monkeypatch.setattr("dotcli.tui.services.config_file", lambda: str(config_path))
    monkeypatch.setattr("dotcli.tui.services.legacy_config_files", lambda: [])
    monkeypatch.setattr("dotcli.tui.services.load_dotclirc", lambda path, legacy_paths: {"hosts": {}})
    monkeypatch.setattr("dotcli.tui.services.dotclirc_dir", lambda path: fragments_root)

    cli_state = load_cli_config_fragments_state("alpha")
    tui_state = load_config_fragments_state("alpha")

    assert cli_state == {
        "current_host": tui_state.current_host,
        "common_fragment": tui_state.common_fragment,
        "host_fragments": tui_state.host_fragments,
    }


def test_cli_and_tui_diagnostics_share_messages(monkeypatch):
    monkeypatch.setattr("dotcli.cli.assets.zsh_service.zsh_doctor", lambda host, context: ["zsh issue"])
    monkeypatch.setattr("dotcli.cli.assets.binaries_service.binary_doctor", lambda: [{"binary": "missing"}])
    monkeypatch.setattr("dotcli.cli.assets.completions_service.completion_doctor", lambda: ["completion issue"])

    monkeypatch.setattr("dotcli.tui.services.zsh_service.zsh_doctor", lambda host, context: ["zsh issue"])
    monkeypatch.setattr("dotcli.tui.services.binaries_service.binary_doctor", lambda: [{"binary": "missing"}])
    monkeypatch.setattr("dotcli.tui.services.completions_service.completion_doctor", lambda: ["completion issue"])

    cli_state = load_cli_diagnostics_state("alpha", "default")
    tui_state = load_diagnostics_state("alpha", "default")

    assert cli_state["messages"] == tui_state.messages


def test_cli_and_tui_shell_asset_mutations_share_operation_shape(monkeypatch):
    calls = []

    def fake_set_shell_asset_enabled(kind, key_or_name, enabled):
        calls.append((kind, key_or_name, enabled))

    monkeypatch.setattr("dotcli.cli.assets.shell_assets_service.set_shell_asset_enabled", fake_set_shell_asset_enabled)
    monkeypatch.setattr("dotcli.tui.services.shell_assets_service.set_shell_asset_enabled", fake_set_shell_asset_enabled)

    cli_result = set_cli_shell_asset_enabled("alias", "gs", True, host="alpha", context="default")
    tui_result = set_tui_shell_asset_enabled("alias", "gs", True, host="alpha", context="default")

    assert cli_result == {"action": tui_result.action, "host": tui_result.host, "summary": tui_result.summary}
    assert calls == [("alias", "gs", True), ("alias", "gs", True)]


def test_cli_and_tui_zsh_mutations_share_operation_shape(monkeypatch):
    set_mode_calls = []
    plugin_calls = []
    normalize_calls = []

    monkeypatch.setattr("dotcli.cli.assets.zsh_service.set_mode", lambda mode: set_mode_calls.append(mode))
    monkeypatch.setattr("dotcli.tui.services.zsh_service.set_mode", lambda mode: set_mode_calls.append(mode))
    monkeypatch.setattr("dotcli.cli.assets.zsh_service.set_plugin_enabled", lambda name, enabled: plugin_calls.append((name, enabled)))
    monkeypatch.setattr("dotcli.tui.services.zsh_service.set_plugin_enabled", lambda name, enabled: plugin_calls.append((name, enabled)))
    monkeypatch.setattr("dotcli.cli.assets.zsh_service.normalize_sources", lambda write_filename_prefixes=False: normalize_calls.append(write_filename_prefixes) or ["a", "b"])
    monkeypatch.setattr("dotcli.tui.services.zsh_service.normalize_sources", lambda write_filename_prefixes=False: normalize_calls.append(write_filename_prefixes) or ["a", "b"])

    cli_mode = set_cli_zsh_mode("full", host="alpha", context="default")
    tui_mode = set_tui_zsh_mode("full", host="alpha", context="default")
    assert cli_mode == {"action": tui_mode.action, "host": tui_mode.host, "summary": tui_mode.summary}

    cli_plugin = set_cli_plugin_enabled("zsh-autosuggestions", False, host="alpha", context="default")
    tui_plugin = set_tui_plugin_enabled("zsh-autosuggestions", False, host="alpha", context="default")
    assert cli_plugin == {"action": tui_plugin.action, "host": tui_plugin.host, "summary": tui_plugin.summary}

    cli_normalize = normalize_cli_zsh_sources(write_filename_prefixes=True, host="alpha", context="default")
    tui_normalize = normalize_tui_zsh_sources(write_filename_prefixes=True, host="alpha", context="default")
    assert cli_normalize == {"action": tui_normalize.action, "host": tui_normalize.host, "summary": tui_normalize.summary}

    assert set_mode_calls == ["full", "full"]
    assert plugin_calls == [("zsh-autosuggestions", False), ("zsh-autosuggestions", False)]
    assert normalize_calls == [True, True]
