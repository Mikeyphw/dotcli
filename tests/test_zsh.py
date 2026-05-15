
from pathlib import Path

from dotcli import zsh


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
groups:
  core:
    enabled: true
    phase: post_zinit
    plugins:
      - plugin: zsh-users/zsh-autosuggestions
        enabled: true
      - plugin: zdharma-continuum/fast-syntax-highlighting
        enabled: false
  completion:
    enabled: true
    phase: post_completion
    plugins:
      - plugin: zsh-users/zsh-completions
        enabled: true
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
            "group_phase": "post_zinit",
            "phase": "post_zinit",
            "_order": 0,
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

    outputs = zsh.render_zsh("testhost", dry_run=False)
    assert (generated / "zshrc").exists()
    assert "zinit.zsh" in outputs["zshrc"]
    assert '[ -f "$HOME/.aliases" ] && source "$HOME/.aliases"' in outputs["post_zinit"]
    assert 'export DOTCLI_CURRENT_HOST=' in outputs["pre_zinit"]
    assert 'export DOTCLI_HOST_PEER_HOST_IP=' in outputs["pre_zinit"]
    assert "dtf_edit()" in outputs["pre_zinit"]

    order = zsh.source_order("testhost")
    assert order[0]["phase"] == "pre_zinit"
    assert any(item["category"] == "plugin" for item in order)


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
    assert '$HOME/.config/dotcli/env/exports.sh' in outputs["pre_zinit"]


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
    assert 'export DOTCLI_CURRENT_REPO_ZSHRC=' in outputs["pre_zinit"]
    assert 'alias ezsh=' in outputs["pre_zinit"]
    assert '"$EDITOR" "$target"' in outputs["pre_zinit"]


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

    zsh.add_group("navigation", phase="post_zinit", description="nav")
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


def test_completion_doctor_reports_useful_issues(tmp_path, monkeypatch):
    manifest = tmp_path / "zsh_plugins.yaml"
    generated = tmp_path / "generated"
    zshrc = tmp_path / ".zshrc"
    _write_plugins(manifest)
    zshrc.write_text("source ~/.zshrc\n", encoding="utf-8")
    monkeypatch.setattr(zsh, "zsh_plugins_file", lambda: manifest)
    monkeypatch.setattr(zsh, "zshrc_file", lambda: zshrc)
    monkeypatch.setattr(zsh, "generated_shell_file", lambda name: generated / name)

    issues = zsh.completion_doctor("testhost")
    assert any("compinit" in issue for issue in issues)
    assert any("generated zshrc is missing" in issue for issue in issues)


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

    issues = zsh.completion_doctor("testhost")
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


def test_add_move_remove_plugin_and_groups(tmp_path, monkeypatch):
    manifest = tmp_path / "zsh_plugins.yaml"
    _write_plugins(manifest)
    monkeypatch.setattr(zsh, "zsh_plugins_file", lambda: manifest)

    zsh.add_group("experimental", phase="post_zinit", description="scratch")
    zsh.add_plugin("junegunn/fzf", "experimental", phase="post_zinit")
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
    (generated / "zshrc").write_text("# generated zshrc\n", encoding="utf-8")
    (generated / "pre_zinit.sh").write_text('fpath+=("$HOME/.completions/common")\n', encoding="utf-8")

    monkeypatch.setattr(zsh, "zsh_plugins_file", lambda: manifest)
    monkeypatch.setattr(zsh, "zshrc_file", lambda: zshrc)
    monkeypatch.setattr(zsh, "generated_shell_file", lambda name: generated / name)
    monkeypatch.setattr(zsh.Path, "home", classmethod(lambda cls: tmp_path))

    zsh.install_hook(zshrc)
    zsh.completion_install()
    issues = zsh.completion_doctor("testhost")
    assert issues == []
