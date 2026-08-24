from __future__ import annotations

from pathlib import Path

import pytest

from dotcli import shell_assets, zsh
from dotcli.invariants import context_from_key, context_key


def _patch_shell_paths(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    dotfiles = tmp_path / "dotfiles"
    (dotfiles / "common" / "sourcing").mkdir(parents=True)
    (dotfiles / "host1" / "home_sourcing").mkdir(parents=True)
    (dotfiles / "bin").mkdir(parents=True)
    monkeypatch.setattr(shell_assets, "DOTFILES_DIR", dotfiles)
    monkeypatch.setattr(shell_assets, "aliases_file", lambda: dotfiles / "bin" / "aliases.yaml")
    monkeypatch.setattr(shell_assets, "env_file", lambda: dotfiles / "bin" / "env.yaml")
    monkeypatch.setattr(shell_assets, "functions_file", lambda: dotfiles / "bin" / "functions.yaml")
    monkeypatch.setattr(
        shell_assets,
        "env_secrets_file",
        lambda: dotfiles / "bin" / "env.secrets.yaml.openssl",
    )
    monkeypatch.setattr(
        shell_assets, "generated_shell_assets_dir", lambda: tmp_path / "generated-assets"
    )
    return dotfiles


def test_ov17_export_false_renders_assignment_without_export(tmp_path, monkeypatch):
    _patch_shell_paths(monkeypatch, tmp_path)
    shell_assets.add_shell_asset("env", "LOCAL_ONLY", value="value", export=False)

    outputs = shell_assets.render_shell_assets("host1", "user", write=True)

    body = outputs["common-exports.sh"]
    assert "LOCAL_ONLY=value" in body
    assert "export LOCAL_ONLY=" not in body


def test_ov17_function_parser_ignores_non_structural_braces(tmp_path, monkeypatch):
    dotfiles = _patch_shell_paths(monkeypatch, tmp_path)
    source = dotfiles / "common" / "sourcing" / "functions.sh"
    source.write_text(
        """first() {
  print -r -- 'literal { }'
  print -r -- \"double } {\"
  print -r -- \"multi {
line } still quoted\"
  value=${name:-{fallback}}
  # comment with } and {
  if true; then
    print ok
  fi
}
second() {
  print second
}
""",
        encoding="utf-8",
    )

    functions, leftovers = shell_assets._parse_function_file(source)

    assert [item["name"] for item in functions] == ["first", "second"]
    assert "value=${name:-{fallback}}" in functions[0]["body"]
    assert leftovers == ""


def test_ov17_pc_common_migrates_and_inventory_scans_it(tmp_path, monkeypatch):
    dotfiles = _patch_shell_paths(monkeypatch, tmp_path)
    pc_aliases = dotfiles / "common" / "sourcing" / "pc-common-aliases.sh"
    pc_aliases.write_text("alias desktop='echo desktop'\n# unmanaged pc\n", encoding="utf-8")

    result = shell_assets.migrate_shell_assets()

    manifest = shell_assets.load_aliases_manifest()
    assert manifest["aliases"]["pc-common__desktop"]["scope"] == "pc-common"
    assert result["imported"]["aliases"] == 1
    assert any(row["scope"] == "pc-common" for row in shell_assets.alias_inventory())


def test_ov17_migration_conflict_preserves_source(tmp_path, monkeypatch):
    dotfiles = _patch_shell_paths(monkeypatch, tmp_path)
    shell_assets.add_shell_asset("alias", "gs", value="'git status'")
    source = dotfiles / "common" / "sourcing" / "aliases.sh"
    source.write_text("alias gs='git status --short'\n", encoding="utf-8")
    before = source.read_bytes()

    with pytest.raises(ValueError, match="migration conflict"):
        shell_assets.migrate_shell_assets()

    assert source.read_bytes() == before
    assert shell_assets.load_aliases_manifest()["aliases"]["gs"]["value"] == "'git status'"


def test_ov17_enable_disable_persists_after_reload(tmp_path, monkeypatch):
    _patch_shell_paths(monkeypatch, tmp_path)
    shell_assets.add_shell_asset("alias", "ll", value="'ls -l'")

    shell_assets.set_shell_asset_enabled("alias", "ll", enabled=False)
    assert shell_assets.load_aliases_manifest()["aliases"]["ll"]["enabled"] is False

    shell_assets.set_shell_asset_enabled("alias", "ll", toggle=True)
    assert shell_assets.load_aliases_manifest()["aliases"]["ll"]["enabled"] is True


def _zsh_hosts() -> dict[str, dict[str, object]]:
    return {
        "local": {
            "enabled": True,
            "user": "alice",
            "ip": "127.0.0.1",
            "port": 22,
            "home": "/home/alice",
        },
        "remote": {
            "enabled": True,
            "user": "bob",
            "ip": "10.0.0.2",
            "port": 2222,
            "home": "/srv/bob",
        },
    }


def _patch_zsh_render(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    generated = tmp_path / "generated"
    hosts = _zsh_hosts()
    monkeypatch.setattr(zsh, "_load_hosts_config", lambda: hosts)
    monkeypatch.setattr(zsh, "get_host", lambda: "local")
    monkeypatch.setattr(zsh, "_load_dotclirc", lambda: {"common": {}, "hosts": {}})
    monkeypatch.setattr(zsh, "load_zsh_plugins_manifest", lambda path=None: {"groups": {}})
    monkeypatch.setattr(zsh, "_discover_contexts", lambda config, manifest, host: ["user"])
    monkeypatch.setattr(zsh, "generated_shell_dir", lambda: generated)
    monkeypatch.setattr(zsh, "render_shell_assets", lambda *args, **kwargs: {})
    monkeypatch.setattr(zsh, "_collect_sourceable_entries", lambda *args, **kwargs: [])
    monkeypatch.setattr(
        zsh,
        "render_tools_init",
        lambda *args, **kwargs: {phase: "" for phase in zsh.INTERNAL_PHASES},
    )
    monkeypatch.setattr(
        zsh,
        "render_zinit_plugins",
        lambda *args, **kwargs: {phase: "" for phase in zsh.INTERNAL_PHASES},
    )
    monkeypatch.setattr(zsh, "_render_generated_shell_context", lambda *args: ["# context"])
    monkeypatch.setattr(zsh, "_compinit_fingerprint", lambda: "fingerprint")
    return generated


def test_ov18_context_keys_are_reversible_and_non_colliding():
    pairs = ["a:b", "a-b", "a.b", "a_b", "chroot:debian"]
    keys = [context_key(item) for item in pairs]

    assert len(keys) == len(set(keys))
    assert [context_from_key(item) for item in keys] == pairs
    assert zsh._context_filename("a:b") != zsh._context_filename("a-b")


def test_ov18_unknown_host_render_fails_before_publication(tmp_path, monkeypatch):
    generated = _patch_zsh_render(monkeypatch, tmp_path)
    generated.mkdir(parents=True)
    current = generated / "current.zsh"
    current.write_text("LOCAL\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Unknown host"):
        zsh.render_zsh("typo", dry_run=False)

    assert current.read_text(encoding="utf-8") == "LOCAL\n"


def test_ov18_remote_render_is_namespaced_and_local_runtime_is_unchanged(
    tmp_path, monkeypatch
):
    generated = _patch_zsh_render(monkeypatch, tmp_path)
    generated.mkdir(parents=True)
    current = generated / "current.zsh"
    current.write_text("LOCAL\n", encoding="utf-8")

    outputs = zsh.render_zsh("remote", dry_run=False)

    assert current.read_text(encoding="utf-8") == "LOCAL\n"
    remote_dir = generated / "hosts" / "remote"
    assert (remote_dir / "current.zsh").exists()
    assert (remote_dir / zsh._context_filename("user")).exists()
    assert "user.zsh" in outputs  # compatibility return alias; not a written runtime file.
    assert not (generated / "user.zsh").exists()


def test_ov18_local_render_garbage_collects_stale_owned_contexts(tmp_path, monkeypatch):
    generated = _patch_zsh_render(monkeypatch, tmp_path)
    generated.mkdir(parents=True)
    stale = generated / "ctx-obsolete.zsh"
    stale.write_text("old\n", encoding="utf-8")
    legacy = generated / "chroot-debian.zsh"
    legacy.write_text("# Generated by dotcli. Do not edit.\nold\n", encoding="utf-8")
    unrelated = generated / "manual.zsh"
    unrelated.write_text("keep\n", encoding="utf-8")

    zsh.render_zsh("local", dry_run=False)

    assert not stale.exists()
    assert not legacy.exists()
    assert unrelated.read_text(encoding="utf-8") == "keep\n"
    assert (generated / zsh._context_filename("user")).exists()


def test_ov18_context_discovery_includes_shell_assets_and_tools(monkeypatch):
    monkeypatch.setattr(zsh, "_load_hosts_config", lambda: _zsh_hosts())
    monkeypatch.setattr(zsh, "alias_rows", lambda *args: [{"contexts": ["asset-only"]}])
    monkeypatch.setattr(zsh, "env_rows", lambda *args: [])
    monkeypatch.setattr(zsh, "function_rows", lambda *args: [])
    monkeypatch.setattr(
        zsh,
        "load_tools_manifest",
        lambda path=None: {"tools": {"tool": {"contexts": ["tool-only"]}}},
    )

    contexts = zsh._discover_contexts({"common": {}, "hosts": {}}, {"groups": {}}, "local")

    assert "asset-only" in contexts
    assert "tool-only" in contexts


def test_ov18_remote_capability_detection_defers_local_machine_checks(monkeypatch):
    monkeypatch.setattr(zsh, "_load_hosts_config", lambda: _zsh_hosts())
    monkeypatch.setattr(zsh, "get_host", lambda: "local")
    plugin = {"detect": {"command": "definitely-not-local"}}
    tool = {"detect": {"command": "definitely-not-local"}}

    assert zsh._plugin_detected(plugin, "remote") is True
    assert zsh._tool_detected(tool, "remote") is True
    assert zsh._plugin_env_matches({"detect": {"env": {"REMOTE_ONLY": "1"}}}, "remote") is True
