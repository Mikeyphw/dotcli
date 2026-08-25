
from pathlib import Path
import shutil
import subprocess

import pytest

from dotcli import shell_assets, zsh


REPO_ROOT = Path(__file__).resolve().parent.parent
ZSH = shutil.which("zsh") or "zsh"


def _write_dotclirc(path: Path) -> None:
    path.write_text(
        """
common:
  sourcing/exports.sh:
      target: .config/dotcli/env/exports.sh
      type: file
      category: sourcing
      sourced: true
      phase: pre_zinit
  home_sourcing/.aliases:
      target: .aliases
      type: file
      category: home_sourcing
      sourced: true
hosts:
  testhost:
    files:
      sourcing/30-host.zsh:
        target: .config/dotcli/env/30-host.zsh
        type: file
        category: sourcing
        sourced: true
""".strip()
        + "\n",
        encoding="utf-8",
    )


def _write_plugins(path: Path) -> None:
    path.write_text(
        """
mode: groups
default_group: misc
groups:
  core:
    enabled: true
    order: 10
    phase: post_init
    plugins:
      - plugin: zsh-users/zsh-autosuggestions
        enabled: true
        order: 10
      - plugin: zdharma-continuum/fast-syntax-highlighting
        enabled: false
        order: 20
  completion:
    enabled: true
    order: 20
    phase: completion
    plugins:
      - plugin: zsh-users/zsh-completions
        enabled: true
        order: 10
        exclude_hosts: [termux]
""".strip()
        + "\n",
        encoding="utf-8",
    )


def _write_hosts(path: Path) -> None:
    path.write_text(
        """
testhost:
  enabled: true
  user: alice
  ip: 192.168.1.10
  port: 2222
  home: /home/alice
peer-host:
  enabled: true
  user: bob
  ip: 10.0.0.5
  port: 22
  home: /srv/bob
""".strip()
        + "\n",
        encoding="utf-8",
    )


def test_resolve_plugins_and_toggle(tmp_path, monkeypatch):
    manifest = tmp_path / "zsh_plugins.yaml"
    _write_plugins(manifest)
    monkeypatch.setattr(zsh, "zsh_plugins_file", lambda: manifest)

    resolved = zsh.resolve_plugins("testhost")
    assert [item["plugin"] for item in resolved] == [
        "zsh-users/zsh-autosuggestions",
        "zsh-users/zsh-completions",
    ]

    zsh.set_plugin_enabled("zsh-users/zsh-autosuggestions", enabled=False)
    after_disable = zsh.resolve_plugins("testhost")
    assert [item["plugin"] for item in after_disable] == ["zsh-users/zsh-completions"]

    zsh.set_plugin_enabled("zsh-users/zsh-completions", enabled=False, host="testhost")
    after_host_disable = zsh.resolve_plugins("testhost")
    assert after_host_disable == []


def test_group_toggle_and_rows(tmp_path, monkeypatch):
    manifest = tmp_path / "zsh_plugins.yaml"
    _write_plugins(manifest)
    monkeypatch.setattr(zsh, "zsh_plugins_file", lambda: manifest)

    rows = zsh.group_rows("testhost")
    assert {row["group"] for row in rows} == {"core", "completion"}

    zsh.set_group_enabled("completion", enabled=False)
    rows_after = {row["group"]: row for row in zsh.group_rows("testhost")}
    assert rows_after["completion"]["enabled"] is False
    assert zsh.resolve_plugins("testhost") == [
        {
            "plugin": "zsh-users/zsh-autosuggestions",
            "enabled": True,
            "group": "core",
            "mode": "groups",
            "context": "user",
            "group_phase": "post_init",
            "group_phase_internal": "post_zinit",
            "phase_public": "post_init",
            "phase": "post_zinit",
            "group_order": 10,
            "order": 10,
            "phase_order": 10,
            "zinit": {},
            "_index": 0,
            "available": True,
        }
    ]


def test_render_zsh_and_source_order(tmp_path, monkeypatch):
    config = tmp_path / "dotclirc.yaml"
    plugins = tmp_path / "zsh_plugins.yaml"
    hosts = tmp_path / "hosts.yaml"
    generated = tmp_path / "generated"
    dotfiles = tmp_path / "dotfiles"
    (dotfiles / "common" / "sourcing").mkdir(parents=True)
    (dotfiles / "testhost" / "home_sourcing").mkdir(parents=True)
    (dotfiles / "testhost" / ".zshrc").write_text("# repo zshrc\n", encoding="utf-8")
    (dotfiles / "common" / "sourcing" / "aliases.sh").write_text("# aliases\n", encoding="utf-8")
    (dotfiles / "common" / "sourcing" / "exports.sh").write_text("# exports\n", encoding="utf-8")
    (dotfiles / "common" / "sourcing" / "functions.sh").write_text("# functions\n", encoding="utf-8")
    (dotfiles / "testhost" / "home_sourcing" / "aliases.sh").write_text("# host aliases\n", encoding="utf-8")
    (dotfiles / "testhost" / "home_sourcing" / "exports.sh").write_text("# host exports\n", encoding="utf-8")
    (dotfiles / "testhost" / "home_sourcing" / "functions.sh").write_text("# host functions\n", encoding="utf-8")

    _write_dotclirc(config)
    _write_plugins(plugins)
    _write_hosts(hosts)

    monkeypatch.setattr(zsh, "config_file", lambda: config)
    monkeypatch.setattr(zsh, "legacy_config_files", lambda: [])
    monkeypatch.setattr(zsh, "hosts_file", lambda: hosts)
    monkeypatch.setattr(zsh, "legacy_hosts_files", lambda: [])
    monkeypatch.setattr(zsh, "zsh_plugins_file", lambda: plugins)
    monkeypatch.setattr(zsh, "generated_shell_dir", lambda: generated)
    monkeypatch.setattr(zsh, "generated_shell_file", lambda name: generated / name)
    monkeypatch.setattr(zsh, "DOTFILES_DIR", dotfiles)
    monkeypatch.setattr(zsh, "DOTCLI_DIR", tmp_path / "repo_root")
    monkeypatch.setattr(zsh, "zshrc_file", lambda: tmp_path / ".zshrc")
    monkeypatch.setattr(shell_assets, "env_secrets_file", lambda: tmp_path / "env.secrets.yaml.openssl")
    monkeypatch.setattr(shell_assets, "env_file", lambda: tmp_path / "env.yaml")
    monkeypatch.setattr(shell_assets, "aliases_file", lambda: tmp_path / "aliases.yaml")
    monkeypatch.setattr(shell_assets, "functions_file", lambda: tmp_path / "functions.yaml")
    monkeypatch.setattr(shutil, "which", lambda command: f"/usr/bin/{command}")

    outputs = zsh.render_zsh("testhost", dry_run=False)
    assert (generated / "zshrc").exists()
    assert "DOTCLI_RUNTIME_CONTEXT" in outputs["current.zsh"]
    assert 'export DOTCLI_CURRENT_HOST=' in outputs["user.zsh"]
    assert 'export DOTCLI_HOST_PEER_HOST_IP=' in outputs["user.zsh"]
    assert "dtf_edit()" in outputs["user.zsh"]
    assert 'command -v fastfetch >/dev/null 2>&1' in outputs["user.zsh"]
    assert outputs["user.zsh"].index("fastfetch") < outputs["user.zsh"].index("oh-my-posh init zsh")
    assert "_dotcli_refresh_fzf_tab" not in outputs["user.zsh"]
    assert "add-zsh-hook precmd _dotcli_refresh_fzf_tab" not in outputs["user.zsh"]
    assert 'omp_cfg="$OMP_THEMES_DIR/$OMP_THEME"' in outputs["user.zsh"]
    assert 'if [[ -f "$omp_cfg" ]]; then' in outputs["user.zsh"]
    assert 'smart_eval oh-my-posh init zsh --config "$omp_cfg"' in outputs["user.zsh"]
    assert "catppuccin_mocha.omp.json" not in outputs["user.zsh"]
    assert "sweet_dark.omp.json" not in outputs["user.zsh"]

    order = zsh.source_order("testhost")
    assert order[0]["phase"] == "pre_zinit"
    assert order[0]["logical_name"] == "fastfetch"
    assert any(item["category"] == "plugin" for item in order)


def test_render_zsh_for_termux_root_skips_pc_common(tmp_path, monkeypatch):
    config = tmp_path / "dotclirc.yaml"
    plugins = tmp_path / "zsh_plugins.yaml"
    hosts = tmp_path / "hosts.yaml"
    generated = tmp_path / "generated"
    dotfiles = tmp_path / "dotfiles"
    (dotfiles / "common" / "sourcing").mkdir(parents=True)
    (dotfiles / "termux_root" / "home_sourcing").mkdir(parents=True)
    (dotfiles / "common" / "sourcing" / "aliases.sh").write_text("# aliases\n", encoding="utf-8")
    (dotfiles / "common" / "sourcing" / "exports.sh").write_text("# exports\n", encoding="utf-8")
    (dotfiles / "common" / "sourcing" / "functions.sh").write_text("# functions\n", encoding="utf-8")
    (dotfiles / "termux_root" / "home_sourcing" / "functions.sh").write_text("# root functions\n", encoding="utf-8")
    (dotfiles / "termux_root" / "home_sourcing" / "aliases.sh").write_text("# root aliases\n", encoding="utf-8")
    (dotfiles / "termux_root" / "home_sourcing" / "exports.sh").write_text("# root exports\n", encoding="utf-8")
    (dotfiles / "termux_root" / "home_sourcing" / "autostart.sh").write_text("# root autostart\n", encoding="utf-8")

    config.write_text(
        """
common:
  sourcing/exports.sh:
      target: .config/dotcli/env/exports.sh
      type: file
      category: sourcing
      sourced: true
hosts:
  termux_root:
    files:
      home_sourcing/functions.sh:
        target: .functions
        type: file
        category: home_sourcing
        sourced: true
""".strip()
        + "\n",
        encoding="utf-8",
    )
    _write_plugins(plugins)
    hosts.write_text(
        """
termux_root:
  enabled: true
  kind: termux
  user: root
  ip: 192.168.15.27
  port: 8022
  home: /data/data/com.termux/files/home
""".strip()
        + "\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(zsh, "config_file", lambda: config)
    monkeypatch.setattr(zsh, "legacy_config_files", lambda: [])
    monkeypatch.setattr(zsh, "hosts_file", lambda: hosts)
    monkeypatch.setattr(zsh, "legacy_hosts_files", lambda: [])
    monkeypatch.setattr(zsh, "zsh_plugins_file", lambda: plugins)
    monkeypatch.setattr(zsh, "generated_shell_dir", lambda: generated)
    monkeypatch.setattr(zsh, "generated_shell_file", lambda name: generated / name)
    monkeypatch.setattr(zsh, "DOTFILES_DIR", dotfiles)
    monkeypatch.setattr(zsh, "DOTCLI_DIR", tmp_path / "repo_root")
    monkeypatch.setattr(zsh, "zshrc_file", lambda: tmp_path / ".zshrc")
    monkeypatch.setattr(shell_assets, "env_secrets_file", lambda: tmp_path / "env.secrets.yaml.openssl")
    monkeypatch.setattr(shell_assets, "env_file", lambda: tmp_path / "env.yaml")
    monkeypatch.setattr(shell_assets, "aliases_file", lambda: tmp_path / "aliases.yaml")
    monkeypatch.setattr(shell_assets, "functions_file", lambda: tmp_path / "functions.yaml")

    outputs = zsh.render_zsh("termux_root", dry_run=False)
    assert "pc-common-functions.sh" not in outputs["user.zsh"]
    assert "pc-common-aliases.sh" not in outputs["user.zsh"]


def test_termux_shell_no_longer_overrides_prompt_theme():
    content = (Path(__file__).resolve().parents[1] / "dotfiles" / "termux" / "sourcing" / "15-termux-shell.zsh").read_text(encoding="utf-8")
    assert "OMP_THEME" not in content


def test_render_zsh_preserves_dot_prefixed_targets(tmp_path, monkeypatch):
    config = tmp_path / "dotclirc.yaml"
    plugins = tmp_path / "zsh_plugins.yaml"
    hosts = tmp_path / "hosts.yaml"
    generated = tmp_path / "generated"
    dotfiles = tmp_path / "dotfiles"
    (dotfiles / "common" / "sourcing").mkdir(parents=True)
    (dotfiles / "testhost" / "home_sourcing").mkdir(parents=True)
    (dotfiles / "common" / "sourcing" / "aliases.sh").write_text("# aliases\n", encoding="utf-8")
    (dotfiles / "common" / "sourcing" / "exports.sh").write_text("# exports\n", encoding="utf-8")
    (dotfiles / "common" / "sourcing" / "functions.sh").write_text("# functions\n", encoding="utf-8")

    _write_dotclirc(config)
    _write_plugins(plugins)
    _write_hosts(hosts)

    monkeypatch.setattr(zsh, "config_file", lambda: config)
    monkeypatch.setattr(zsh, "legacy_config_files", lambda: [])
    monkeypatch.setattr(zsh, "hosts_file", lambda: hosts)
    monkeypatch.setattr(zsh, "legacy_hosts_files", lambda: [])
    monkeypatch.setattr(zsh, "zsh_plugins_file", lambda: plugins)
    monkeypatch.setattr(zsh, "generated_shell_dir", lambda: generated)
    monkeypatch.setattr(zsh, "generated_shell_file", lambda name: generated / name)
    monkeypatch.setattr(zsh, "DOTFILES_DIR", dotfiles)
    monkeypatch.setattr(zsh, "DOTCLI_DIR", tmp_path / "repo_root")
    monkeypatch.setattr(zsh, "zshrc_file", lambda: tmp_path / ".zshrc")

    outputs = zsh.render_zsh("testhost", dry_run=True)
    assert '$HOME/.config/dotcli/env/exports.sh' in outputs["user.zsh"]


def test_normalize_host_env_key():
    assert zsh._normalize_host_env_key("mike_550XDA") == "MIKE_550XDA"
    assert zsh._normalize_host_env_key("peer-host.example") == "PEER_HOST_EXAMPLE"


def test_render_zsh_includes_editor_aliases_and_targets(tmp_path, monkeypatch):
    config = tmp_path / "dotclirc.yaml"
    plugins = tmp_path / "zsh_plugins.yaml"
    hosts = tmp_path / "hosts.yaml"
    dotfiles = tmp_path / "dotfiles"
    (dotfiles / "common" / "sourcing").mkdir(parents=True)
    (dotfiles / "testhost" / "home_sourcing").mkdir(parents=True)
    (dotfiles / "testhost" / ".zshrc").write_text("# repo zshrc\n", encoding="utf-8")
    (dotfiles / "common" / "sourcing" / "aliases.sh").write_text("# aliases\n", encoding="utf-8")
    (dotfiles / "common" / "sourcing" / "exports.sh").write_text("# exports\n", encoding="utf-8")
    (dotfiles / "common" / "sourcing" / "functions.sh").write_text("# functions\n", encoding="utf-8")
    (dotfiles / "testhost" / "home_sourcing" / "aliases.sh").write_text("# host aliases\n", encoding="utf-8")
    (dotfiles / "testhost" / "home_sourcing" / "exports.sh").write_text("# host exports\n", encoding="utf-8")
    (dotfiles / "testhost" / "home_sourcing" / "functions.sh").write_text("# host functions\n", encoding="utf-8")
    (dotfiles / "testhost" / "home_sourcing" / "autostart.sh").write_text("# host autostart\n", encoding="utf-8")

    _write_dotclirc(config)
    _write_plugins(plugins)
    _write_hosts(hosts)

    monkeypatch.setattr(zsh, "config_file", lambda: config)
    monkeypatch.setattr(zsh, "legacy_config_files", lambda: [])
    monkeypatch.setattr(zsh, "hosts_file", lambda: hosts)
    monkeypatch.setattr(zsh, "legacy_hosts_files", lambda: [])
    monkeypatch.setattr(zsh, "zsh_plugins_file", lambda: plugins)
    monkeypatch.setattr(zsh, "generated_shell_dir", lambda: tmp_path / "generated")
    monkeypatch.setattr(zsh, "generated_shell_file", lambda name: tmp_path / "generated" / name)
    monkeypatch.setattr(zsh, "DOTFILES_DIR", dotfiles)
    monkeypatch.setattr(zsh, "DOTCLI_DIR", tmp_path / "repo_root")
    monkeypatch.setattr(zsh, "zshrc_file", lambda: tmp_path / ".zshrc")

    outputs = zsh.render_zsh("testhost", dry_run=True)
    assert 'export DOTCLI_CURRENT_REPO_ZSHRC=' in outputs["user.zsh"]
    assert 'alias ezsh=' in outputs["user.zsh"]
    assert '"$EDITOR" "$target"' in outputs["user.zsh"]


def test_render_zsh_skips_fastfetch_for_admin_context(tmp_path, monkeypatch):
    config = tmp_path / "dotclirc.yaml"
    plugins = tmp_path / "zsh_plugins.yaml"
    hosts = tmp_path / "hosts.yaml"
    dotfiles = tmp_path / "dotfiles"
    (dotfiles / "common" / "sourcing").mkdir(parents=True)
    (dotfiles / "testhost" / "home_sourcing").mkdir(parents=True)
    (dotfiles / "common" / "sourcing" / "aliases.sh").write_text("# aliases\n", encoding="utf-8")
    (dotfiles / "common" / "sourcing" / "exports.sh").write_text("# exports\n", encoding="utf-8")
    (dotfiles / "common" / "sourcing" / "functions.sh").write_text("# functions\n", encoding="utf-8")

    _write_dotclirc(config)
    _write_plugins(plugins)
    _write_hosts(hosts)

    monkeypatch.setattr(zsh, "config_file", lambda: config)
    monkeypatch.setattr(zsh, "legacy_config_files", lambda: [])
    monkeypatch.setattr(zsh, "hosts_file", lambda: hosts)
    monkeypatch.setattr(zsh, "legacy_hosts_files", lambda: [])
    monkeypatch.setattr(zsh, "zsh_plugins_file", lambda: plugins)
    monkeypatch.setattr(zsh, "generated_shell_dir", lambda: tmp_path / "generated")
    monkeypatch.setattr(zsh, "generated_shell_file", lambda name: tmp_path / "generated" / name)
    monkeypatch.setattr(zsh, "DOTFILES_DIR", dotfiles)
    monkeypatch.setattr(zsh, "DOTCLI_DIR", tmp_path / "repo_root")
    monkeypatch.setattr(zsh, "zshrc_file", lambda: tmp_path / ".zshrc")

    outputs = zsh.render_zsh("testhost", dry_run=True, context="sudo")
    assert "fastfetch" not in outputs["sudo.zsh"]
    assert all(item["logical_name"] != "fastfetch" for item in zsh.source_order("testhost", "sudo"))


def test_sync_tool_init_excludes_fastfetch_block(tmp_path, monkeypatch):
    dotfiles = tmp_path / "dotfiles"
    common_sourcing = dotfiles / "common" / "sourcing"
    common_sourcing.mkdir(parents=True)
    hosts = tmp_path / "hosts.yaml"
    config = tmp_path / "dotclirc.yaml"
    plugins = tmp_path / "zsh_plugins.yaml"

    _write_dotclirc(config)
    _write_plugins(plugins)
    _write_hosts(hosts)

    monkeypatch.setattr(zsh, "DOTFILES_DIR", dotfiles)
    monkeypatch.setattr(zsh, "config_file", lambda: config)
    monkeypatch.setattr(zsh, "legacy_config_files", lambda: [])
    monkeypatch.setattr(zsh, "hosts_file", lambda: hosts)
    monkeypatch.setattr(zsh, "legacy_hosts_files", lambda: [])
    monkeypatch.setattr(zsh, "zsh_plugins_file", lambda: plugins)
    monkeypatch.setattr(zsh, "_tool_detected", lambda tool, host=None: True)

    target = zsh.sync_tool_init(host="testhost", context="user")
    content = target.read_text(encoding="utf-8")
    assert "fastfetch" not in content
    assert 'omp_cfg="$OMP_THEMES_DIR/$OMP_THEME"' in content
    assert 'smart_eval oh-my-posh init zsh --config "$omp_cfg"' in content
    assert "catppuccin_mocha.omp.json" not in content


@pytest.mark.skipif(shutil.which("zsh") is None, reason="zsh executable required")
def test_oh_my_posh_init_skips_missing_theme(tmp_path):
    theme_dir = tmp_path / "themes"
    theme_dir.mkdir()
    init_file = REPO_ROOT / "dotfiles" / "common" / "sourcing" / "90-tool-init.zsh"
    script = f"""
      setopt no_unset
      smart_eval() {{
        if [[ "$1" == oh-my-posh ]]; then
          print -r -- "UNEXPECTED: $*"
        fi
        return 0
      }}
      export FZF_DEFAULT_OPTS=""
      export OMP_THEMES_DIR="{theme_dir}"
      export OMP_THEME="missing.omp.json"
      source "{init_file}"
    """

    result = subprocess.run(
        [ZSH, "-c", script],
        text=True,
        capture_output=True,
        check=True,
    )

    assert result.stdout == ""
    assert result.stderr == ""


@pytest.mark.skipif(shutil.which("zsh") is None, reason="zsh executable required")
def test_oh_my_posh_init_uses_existing_theme(tmp_path):
    theme_dir = tmp_path / "themes"
    theme_dir.mkdir()
    theme_file = theme_dir / "custom.omp.json"
    theme_file.write_text("{}", encoding="utf-8")
    init_file = REPO_ROOT / "dotfiles" / "common" / "sourcing" / "90-tool-init.zsh"
    script = f"""
      smart_eval() {{
        if [[ "$1" == oh-my-posh ]]; then
          print -r -- "$*"
        fi
        return 0
      }}
      export OMP_THEMES_DIR="{theme_dir}"
      export OMP_THEME="custom.omp.json"
      source "{init_file}"
    """

    result = subprocess.run(
        [ZSH, "-c", script],
        text=True,
        capture_output=True,
        check=True,
    )

    assert f"oh-my-posh init zsh --config {theme_file}" in result.stdout
    assert "catppuccin_mocha.omp.json" not in result.stdout


@pytest.mark.skipif(shutil.which("zsh") is None, reason="zsh executable required")
def test_oh_my_posh_init_uses_config_dir_default(tmp_path):
    theme_dir = tmp_path / ".config" / "oh-my-posh" / "themes"
    theme_dir.mkdir(parents=True)
    theme_file = theme_dir / "custom.omp.json"
    theme_file.write_text("{}", encoding="utf-8")
    init_file = REPO_ROOT / "dotfiles" / "common" / "sourcing" / "90-tool-init.zsh"
    env_file = REPO_ROOT / "dotfiles" / "common" / "sourcing" / "10-zsh-env.zsh"
    script = f"""
      export HOME="{tmp_path}"
      unset OMP_THEMES_DIR
      export OMP_THEME="custom.omp.json"
      source "{env_file}"
      smart_eval() {{
        if [[ "$1" == oh-my-posh ]]; then
          print -r -- "$*"
        fi
        return 0
      }}
      source "{init_file}"
    """

    result = subprocess.run(
        [ZSH, "-c", script],
        text=True,
        capture_output=True,
        check=True,
    )

    assert f"oh-my-posh init zsh --config {theme_file}" in result.stdout
    assert "CONFIG ERROR" not in result.stdout


def test_zsh_doctor_reports_missing_manifest_and_hook(tmp_path, monkeypatch):
    config = tmp_path / "dotclirc.yaml"
    _write_dotclirc(config)
    monkeypatch.setattr(zsh, "config_file", lambda: config)
    monkeypatch.setattr(zsh, "legacy_config_files", lambda: [])
    monkeypatch.setattr(zsh, "zsh_plugins_file", lambda: tmp_path / "missing_plugins.yaml")
    monkeypatch.setattr(zsh, "zshrc_file", lambda: tmp_path / ".zshrc")
    issues = zsh.zsh_doctor("testhost")
    assert any("no zinit groups configured" in issue for issue in issues)
    assert any("hook" in issue for issue in issues)


def test_plugin_group_mutation_and_hook_workflow(tmp_path, monkeypatch):
    manifest = tmp_path / "zsh_plugins.yaml"
    zshrc = tmp_path / ".zshrc"
    generated = tmp_path / "generated"
    _write_plugins(manifest)
    monkeypatch.setattr(zsh, "zsh_plugins_file", lambda: manifest)
    monkeypatch.setattr(zsh, "zshrc_file", lambda: zshrc)
    monkeypatch.setattr(zsh, "generated_shell_file", lambda name: generated / name)

    zsh.add_group("navigation", phase="post_init", description="nav")
    zsh.add_plugin("Aloxaf/fzf-tab", group="navigation")
    zsh.move_plugin("Aloxaf/fzf-tab", "core", source_group="navigation")
    rows = zsh.plugin_rows()
    assert any(row["plugin"] == "Aloxaf/fzf-tab" and row["group"] == "core" for row in rows)

    zsh.rename_group("navigation", "nav")
    assert any(row["group"] == "nav" for row in zsh.group_rows())
    zsh.remove_group("nav")
    assert all(row["group"] != "nav" for row in zsh.group_rows())

    status_before = zsh.hook_status()
    assert status_before["status"] == "missing"
    install_status = zsh.install_hook()
    assert install_status["status"] == "installed"
    assert zsh.HOOK_START in zshrc.read_text(encoding="utf-8")
    remove_status = zsh.remove_hook()
    assert remove_status["removed"] is True


def test_add_plugin_rejects_empty_name(tmp_path, monkeypatch):
    manifest = tmp_path / "zsh_plugins.yaml"
    _write_plugins(manifest)
    monkeypatch.setattr(zsh, "zsh_plugins_file", lambda: manifest)

    with pytest.raises(ValueError, match="Plugin name is required"):
        zsh.add_plugin("")


def test_add_group_rejects_empty_name(tmp_path, monkeypatch):
    manifest = tmp_path / "zsh_plugins.yaml"
    _write_plugins(manifest)
    monkeypatch.setattr(zsh, "zsh_plugins_file", lambda: manifest)

    with pytest.raises(ValueError, match="Group name is required"):
        zsh.add_group("")


def test_completion_doctor_reports_useful_issues(tmp_path, monkeypatch):
    manifest = tmp_path / "zsh_plugins.yaml"
    generated = tmp_path / "generated"
    zshrc = tmp_path / ".zshrc"
    _write_plugins(manifest)
    zshrc.write_text("source ~/.zshrc\n", encoding="utf-8")
    monkeypatch.setattr(zsh, "zsh_plugins_file", lambda: manifest)
    monkeypatch.setattr(zsh, "zshrc_file", lambda: zshrc)
    monkeypatch.setattr(zsh, "generated_shell_file", lambda name: generated / name)

    issues = zsh.completion_doctor("testhost", "user")
    assert any("compinit" in issue for issue in issues)
    assert any("generated current.zsh is missing" in issue for issue in issues)


def test_completion_install_and_doctor(tmp_path, monkeypatch):
    completion_dir = tmp_path / ".local" / "share" / "zsh" / "site-functions"
    zshrc = tmp_path / ".zshrc"
    zshrc.write_text("autoload -Uz compinit\ncompinit\n", encoding="utf-8")
    generated = tmp_path / "generated"
    generated.mkdir()
    (generated / "zshrc").write_text("# generated\n", encoding="utf-8")
    manifest = tmp_path / "zsh_plugins.yaml"
    _write_plugins(manifest)

    monkeypatch.setattr(zsh, "zshrc_file", lambda: zshrc)
    monkeypatch.setattr(zsh, "generated_shell_file", lambda name: generated / name)
    monkeypatch.setattr(zsh, "zsh_plugins_file", lambda: manifest)
    monkeypatch.setattr(zsh.Path, "home", classmethod(lambda cls: tmp_path))

    status = zsh.completion_install()
    assert status["installed"] is True
    assert status["path"].exists()

    issues = zsh.completion_doctor("testhost", "user")
    assert all("completion file is missing" not in issue for issue in issues)


def test_completion_script_uses_dynamic_candidate_callbacks():
    script = zsh.completion_script()
    assert "dotcli zsh completion candidates" in script
    assert "_dotcli_use_fzf()" in script
    assert "_dotcli_complete_candidates hosts" in script


def test_completion_candidates_are_dynamic(tmp_path, monkeypatch):
    manifest = tmp_path / "zsh_plugins.yaml"
    hosts = tmp_path / "hosts.yaml"
    _write_plugins(manifest)
    _write_hosts(hosts)
    monkeypatch.setattr(zsh, "zsh_plugins_file", lambda: manifest)
    monkeypatch.setattr(zsh, "hosts_file", lambda: hosts)
    monkeypatch.setattr(zsh, "legacy_hosts_files", lambda: [])

    assert "host" in zsh.completion_candidates("commands")
    assert zsh.completion_candidates("host_commands") == ["add", "edit", "list", "remove", "show"]
    assert zsh.completion_candidates("hosts") == ["peer-host", "testhost"]
    assert "zsh-users/zsh-autosuggestions" in zsh.completion_candidates("plugins")
    assert zsh.completion_candidates("groups") == ["completion", "core"]
    assert "startup" in zsh.completion_candidates("zsh_commands")
    assert "trace" in zsh.completion_candidates("zsh_commands")
    assert "unused" in zsh.completion_candidates("zsh_commands")
    assert "checklist" in zsh.completion_candidates("zsh_plugin_commands")
    assert "checklist" in zsh.completion_candidates("zsh_group_commands")
    assert zsh.completion_candidates("zsh_zinit_commands") == ["blocks", "completions", "doctor", "order", "why"]
    assert "bin" in zsh.completion_candidates("commands")
    assert "alias" in zsh.completion_candidates("commands")
    assert "env" in zsh.completion_candidates("commands")
    assert "function" in zsh.completion_candidates("commands")


def test_completion_candidates_use_binary_names_without_completion_assets(monkeypatch):
    calls = []

    def fake_binary_names(*, include_completion_assets=False):
        calls.append(include_completion_assets)
        return ["hello"]

    monkeypatch.setattr(zsh, "binary_names", fake_binary_names)

    assert zsh.completion_candidates("binaries") == ["hello"]
    assert calls == [False]


def test_zsh_inspection_helpers(tmp_path, monkeypatch):
    config = tmp_path / "dotclirc.yaml"
    plugins = tmp_path / "zsh_plugins.yaml"
    hosts = tmp_path / "hosts.yaml"
    dotfiles = tmp_path / "dotfiles"
    home = tmp_path / "home"
    (dotfiles / "common" / "sourcing").mkdir(parents=True)
    (dotfiles / "testhost" / "home_sourcing").mkdir(parents=True)
    (dotfiles / "common" / "sourcing" / "aliases.sh").write_text("# aliases\n", encoding="utf-8")
    (dotfiles / "common" / "sourcing" / "exports.sh").write_text("# exports\n", encoding="utf-8")
    (dotfiles / "common" / "sourcing" / "functions.sh").write_text("# functions\n", encoding="utf-8")

    _write_dotclirc(config)
    _write_plugins(plugins)
    _write_hosts(hosts)

    monkeypatch.setattr(zsh, "config_file", lambda: config)
    monkeypatch.setattr(zsh, "legacy_config_files", lambda: [])
    monkeypatch.setattr(zsh, "hosts_file", lambda: hosts)
    monkeypatch.setattr(zsh, "legacy_hosts_files", lambda: [])
    monkeypatch.setattr(zsh, "zsh_plugins_file", lambda: plugins)
    monkeypatch.setattr(zsh, "generated_shell_dir", lambda: tmp_path / "generated")
    monkeypatch.setattr(zsh, "generated_shell_file", lambda name: tmp_path / "generated" / name)
    monkeypatch.setattr(zsh, "DOTFILES_DIR", dotfiles)
    monkeypatch.setattr(zsh.Path, "home", classmethod(lambda cls: home))

    files = zsh.zsh_files("testhost")
    assert any(row["logical_name"] == "sourcing/exports.sh" for row in files)
    assert zsh.zsh_missing("testhost")
    phases = {row["phase"]: row for row in zsh.zsh_phases("testhost")}
    assert phases["post_init"]["plugins"] >= 1
    why = zsh.zsh_why("testhost", "zsh-users/zsh-autosuggestions")
    assert why["logical_name"] == "zsh-users/zsh-autosuggestions"
    zwhy = zsh.zinit_why("testhost", "zsh-users/zsh-autosuggestions")
    assert zwhy["group"] == "core"
    blocks = zsh.zinit_blocks("testhost")
    assert any("zinit light zsh-users/zsh-autosuggestions" in row["content"] for row in blocks)


def test_add_move_remove_plugin_and_groups(tmp_path, monkeypatch):
    manifest = tmp_path / "zsh_plugins.yaml"
    _write_plugins(manifest)
    monkeypatch.setattr(zsh, "zsh_plugins_file", lambda: manifest)

    zsh.add_group("experimental", phase="post_init", description="scratch")
    zsh.add_plugin("junegunn/fzf", "experimental", phase="post_init")
    rows = zsh.plugin_rows("testhost")
    assert any(row["plugin"] == "junegunn/fzf" and row["group"] == "experimental" for row in rows)

    zsh.move_plugin("junegunn/fzf", "core", source_group="experimental")
    rows = zsh.plugin_rows("testhost")
    assert any(row["plugin"] == "junegunn/fzf" and row["group"] == "core" for row in rows)

    zsh.rename_group("experimental", "experimental-old")
    groups = zsh.group_rows("testhost")
    assert any(row["group"] == "experimental-old" for row in groups)

    zsh.remove_plugin("junegunn/fzf", group="core")
    assert all(row["plugin"] != "junegunn/fzf" for row in zsh.plugin_rows("testhost"))


def test_pattern_plugin_workflows_and_unused(tmp_path, monkeypatch):
    manifest = tmp_path / "zsh_plugins.yaml"
    _write_plugins(manifest)
    monkeypatch.setattr(zsh, "zsh_plugins_file", lambda: manifest)

    updates = zsh.set_plugins_enabled_by_pattern("zsh-users/*", enabled=False)
    assert any(item["plugin"] == "zsh-users/zsh-autosuggestions" for item in updates)
    unused = zsh.zsh_unused("testhost")
    assert any(item["kind"] == "plugin" and item["name"] == "zsh-users/zsh-autosuggestions" for item in unused)

    removed = zsh.remove_plugins_by_pattern("zsh-users/zsh-completions")
    assert any(item["plugin"] == "zsh-users/zsh-completions" for item in removed)
    assert all(row["plugin"] != "zsh-users/zsh-completions" for row in zsh.plugin_rows("testhost"))


def test_completion_doctor_passes_with_rendered_setup(tmp_path, monkeypatch):
    manifest = tmp_path / "zsh_plugins.yaml"
    _write_plugins(manifest)
    zshrc = tmp_path / ".zshrc"
    zshrc.write_text(
        "autoload -Uz compinit\ncompinit\nsource ~/.zinit/bin/zinit.zsh\n",
        encoding="utf-8",
    )
    generated = tmp_path / "generated"
    generated.mkdir()
    (generated / "current.zsh").write_text('DOTCLI_RUNTIME_HOST="${DOTCLI_PARENT_HOST:-testhost}"\n', encoding="utf-8")
    (generated / "user.zsh").write_text('fpath+=("$HOME/.completions/common")\nautoload -Uz compinit\ncompinit\n', encoding="utf-8")
    (generated / "ctx-user.zsh").write_text('fpath+=("$HOME/.completions/common")\n', encoding="utf-8")
    sourcing_dir = tmp_path / ".config" / "dotcli" / "sourcing"
    sourcing_dir.mkdir(parents=True)
    for name in ["10-zsh-env.zsh", "exports.sh", "aliases.sh", "functions.sh", "fzf.zsh", "config.sh", "zoxide.zsh", "rust-utils.zsh"]:
        (sourcing_dir / name).write_text("# sourced\n", encoding="utf-8")

    monkeypatch.setattr(zsh, "zsh_plugins_file", lambda: manifest)
    monkeypatch.setattr(zsh, "zshrc_file", lambda: zshrc)
    monkeypatch.setattr(zsh, "generated_shell_file", lambda name: generated / name)
    monkeypatch.setattr(zsh.Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr(zsh, "startup_doctor", lambda host, context=None: [])

    zsh.install_hook(zshrc)
    zsh.completion_install()
    issues = zsh.completion_doctor("testhost", "user")
    assert issues == []
