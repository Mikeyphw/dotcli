from __future__ import annotations

import os
from types import SimpleNamespace
from pathlib import Path

import pytest

from dotcli import shell_assets


def _patch_paths(monkeypatch, tmp_path):
    dotfiles = tmp_path / "dotfiles"
    (dotfiles / "common" / "sourcing").mkdir(parents=True)
    (dotfiles / "host1" / "home_sourcing").mkdir(parents=True)
    (dotfiles / "bin").mkdir(parents=True)
    monkeypatch.setattr(shell_assets, "DOTFILES_DIR", dotfiles)
    monkeypatch.setattr(shell_assets, "aliases_file", lambda: dotfiles / "bin" / "aliases.yaml")
    monkeypatch.setattr(shell_assets, "env_file", lambda: dotfiles / "bin" / "env.yaml")
    monkeypatch.setattr(shell_assets, "functions_file", lambda: dotfiles / "bin" / "functions.yaml")
    monkeypatch.setattr(shell_assets, "env_secrets_file", lambda: dotfiles / "bin" / "env.secrets.yaml.openssl")
    monkeypatch.setattr(shell_assets, "generated_shell_assets_dir", lambda: tmp_path / "generated-assets")
    return dotfiles


def _tty_stub() -> SimpleNamespace:
    return SimpleNamespace(isatty=lambda: True)


def test_add_secret_env_and_render_assets(tmp_path, monkeypatch):
    dotfiles = _patch_paths(monkeypatch, tmp_path)
    monkeypatch.setenv(shell_assets.SECRET_KEY_ENV, "test-passphrase")

    shell_assets.add_shell_asset("env", "API_TOKEN", value="super-secret", secret=True)
    shell_assets.add_shell_asset("alias", "ll", value="'ls -l'")
    shell_assets.add_shell_asset("alias", "pc", value="'echo pc'", scope="pc-common")
    shell_assets.add_shell_asset("alias", "xcpp", value="'xclip -selection clipboard'", scope="pc-common")
    shell_assets.add_shell_asset("alias", "cb", value="'flatpak run app.getclipboard.Clipboard'", scope="pc-common")
    shell_assets.add_shell_asset("function", "have", body='command -v "$1" >/dev/null 2>&1', scope="pc-common")
    shell_assets.add_shell_asset(
        "function",
        "alias_if_have",
        body='  local name="$1"\n  shift\n  local bin="${1%% *}"\n  have "$bin" || return 0\n  alias "${name}=$*"',
        scope="pc-common",
    )
    shell_assets.add_shell_asset(
        "function",
        "path_prepend",
        body='  [ -d "$1" ] || return 0\n  case ":${PATH-}:" in\n    *":$1:"*) return 0 ;;\n    "") PATH="$1" ;;\n    *) PATH="$1:$PATH" ;;\n  esac',
        scope="pc-common",
    )
    shell_assets.add_shell_asset(
        "function",
        "path_append",
        body='  [ -d "$1" ] || return 0\n  case ":${PATH-}:" in\n    *":$1:"*) return 0 ;;\n    "") PATH="$1" ;;\n    *) PATH="$PATH:$1" ;;\n  esac',
        scope="pc-common",
    )
    shell_assets.add_shell_asset("function", "wineRunnerMan", body='wineRunnersManager && source "$HOME/.zshrc";', scope="pc-common")
    shell_assets.add_shell_asset("function", "mkcd", body='mkdir -p "$1"\ncd "$1"')

    outputs = shell_assets.render_shell_assets("host1", "user", write=True)

    assert "common-exports.sh" in outputs
    assert "pc-common-functions.sh" in outputs
    assert "pc-common-aliases.sh" in outputs
    exports_path = tmp_path / "generated-assets" / "host1" / "user" / "common-exports.sh"
    assert exports_path.exists()
    assert "export API_TOKEN=" in exports_path.read_text(encoding="utf-8")
    assert "alias ll='ls -l'" in (tmp_path / "generated-assets" / "host1" / "user" / "common-aliases.sh").read_text(encoding="utf-8")
    assert "alias pc='echo pc'" in (tmp_path / "generated-assets" / "host1" / "user" / "pc-common-aliases.sh").read_text(encoding="utf-8")
    assert "have() {" in (tmp_path / "generated-assets" / "host1" / "user" / "pc-common-functions.sh").read_text(encoding="utf-8")
    assert any(row["name"] == "pc" for row in shell_assets.alias_rows("host1", "user"))
    assert not any(row["name"] == "pc" and row["active_for_runtime"] for row in shell_assets.alias_rows("termux", "user"))


def test_env_manifest_defaults_omp_themes_dir_to_config_path():
    repo_env = Path(__file__).resolve().parent.parent / "dotfiles" / "bin" / "env.yaml"
    data = shell_assets.load_env_manifest(repo_env)

    entry = data["env"]["OMP_THEMES_DIR"]
    assert entry["scope"] == "common"
    assert entry["value"] == '"${OMP_THEMES_DIR:-$HOME/.config/oh-my-posh/themes}"'


def test_termux_root_skips_pc_common_assets(tmp_path, monkeypatch):
    _patch_paths(monkeypatch, tmp_path)
    monkeypatch.setenv(shell_assets.SECRET_KEY_ENV, "test-passphrase")

    shell_assets.add_shell_asset("alias", "pc", value="'echo pc'", scope="pc-common")
    shell_assets.add_shell_asset("function", "have", body='command -v "$1" >/dev/null 2>&1', scope="pc-common")

    outputs = shell_assets.render_shell_assets("termux_root", "user", write=True)

    assert "alias pc='echo pc'" not in outputs["pc-common-aliases.sh"]
    assert "have() {" not in outputs["pc-common-functions.sh"]
    assert (tmp_path / "generated-assets" / "termux_root" / "user" / "pc-common-aliases.sh").exists()


def test_migrate_shell_assets_rewrites_stubs_and_imports_entries(tmp_path, monkeypatch):
    dotfiles = _patch_paths(monkeypatch, tmp_path)
    monkeypatch.setenv(shell_assets.SECRET_KEY_ENV, "test-passphrase")
    common_aliases = dotfiles / "common" / "sourcing" / "aliases.sh"
    common_aliases.write_text("alias gs='git status'\nfoo() {\n  echo hi\n}\n# leftover\n", encoding="utf-8")
    common_exports = dotfiles / "common" / "sourcing" / "exports.sh"
    common_exports.write_text('export EDITOR="nvim"\n# comment\n', encoding="utf-8")
    common_functions = dotfiles / "common" / "sourcing" / "functions.sh"
    common_functions.write_text('bar() {\n  echo bar\n}\n', encoding="utf-8")
    host_aliases = dotfiles / "host1" / "home_sourcing" / "aliases.sh"
    host_aliases.write_text("alias k='kubectl'\n", encoding="utf-8")
    host_exports = dotfiles / "host1" / "home_sourcing" / "exports.sh"
    host_exports.write_text("export HOST_ONLY=1\n", encoding="utf-8")
    host_functions = dotfiles / "host1" / "home_sourcing" / "functions.sh"
    host_functions.write_text('host_fn() {\n  echo host\n}\n', encoding="utf-8")

    result = shell_assets.migrate_shell_assets()

    assert result["imported"]["aliases"] >= 2
    assert result["imported"]["functions"] >= 3
    aliases = shell_assets.alias_rows("host1", "user")
    assert any(row["name"] == "gs" for row in aliases)
    functions = shell_assets.function_rows("host1", "user")
    assert any(row["name"] == "foo" for row in functions)
    assert "Managed by dotcli" in common_aliases.read_text(encoding="utf-8")
    assert "common-aliases.sh" in common_aliases.read_text(encoding="utf-8")


def test_env_doctor_reports_missing_secret_value(tmp_path, monkeypatch):
    _patch_paths(monkeypatch, tmp_path)
    data = {
        "env": {
            "API_TOKEN": {
                "enabled": True,
                "scope": "common",
                "name": "API_TOKEN",
                "secret_ref": "api_token",
                "description": "secret",
                "tags": ["common"],
                "order": 10,
                "export": True,
            }
        }
    }
    shell_assets.save_env_manifest(data)

    issues = shell_assets.env_doctor("host1", "user")

    assert any("missing secret value" in problem for issue in issues for problem in issue["problems"])


def test_secret_prompt_used_when_env_var_missing(tmp_path, monkeypatch):
    _patch_paths(monkeypatch, tmp_path)
    monkeypatch.delenv(shell_assets.SECRET_KEY_ENV, raising=False)
    monkeypatch.setattr(shell_assets.sys, "stdin", _tty_stub())
    monkeypatch.setattr(shell_assets.sys, "stderr", _tty_stub())
    monkeypatch.setattr(shell_assets.getpass, "getpass", lambda prompt: "prompt-pass")

    shell_assets.add_shell_asset("env", "API_TOKEN", value="super-secret", secret=True)
    outputs = shell_assets.render_shell_assets("host1", "user", write=True)

    assert os.environ[shell_assets.SECRET_KEY_ENV] == "prompt-pass"
    assert "export API_TOKEN=" in outputs["common-exports.sh"]


def test_secret_render_without_key_preserves_previous_output(tmp_path, monkeypatch):
    _patch_paths(monkeypatch, tmp_path)
    monkeypatch.setenv(shell_assets.SECRET_KEY_ENV, "test-passphrase")
    shell_assets.add_shell_asset("env", "API_TOKEN", value="super-secret", secret=True)
    shell_assets.add_shell_asset("env", "EDITOR", value="nvim")
    shell_assets.render_shell_assets("host1", "user", write=True)
    output_path = (
        tmp_path / "generated-assets" / "host1" / "user" / "common-exports.sh"
    )
    before = output_path.read_bytes()

    monkeypatch.delenv(shell_assets.SECRET_KEY_ENV, raising=False)
    monkeypatch.setattr(shell_assets.sys.stdin, "isatty", lambda: False)
    monkeypatch.setattr(shell_assets.sys.stderr, "isatty", lambda: False)

    with pytest.raises(ValueError, match="DOTCLI_SECRET_KEY is required to decrypt"):
        shell_assets.render_shell_assets("host1", "user", write=True)

    assert output_path.read_bytes() == before


def test_secret_prompt_rejected_without_tty(tmp_path, monkeypatch):
    _patch_paths(monkeypatch, tmp_path)
    monkeypatch.delenv(shell_assets.SECRET_KEY_ENV, raising=False)
    monkeypatch.setattr(shell_assets.sys.stdin, "isatty", lambda: False)
    monkeypatch.setattr(shell_assets.sys.stderr, "isatty", lambda: False)

    with pytest.raises(ValueError, match="DOTCLI_SECRET_KEY is required to encrypt"):
        shell_assets.add_shell_asset("env", "API_TOKEN", value="super-secret", secret=True)


def test_secret_prompt_rejects_empty_passphrase(tmp_path, monkeypatch):
    _patch_paths(monkeypatch, tmp_path)
    monkeypatch.delenv(shell_assets.SECRET_KEY_ENV, raising=False)
    monkeypatch.setattr(shell_assets.sys, "stdin", _tty_stub())
    monkeypatch.setattr(shell_assets.sys, "stderr", _tty_stub())
    monkeypatch.setattr(shell_assets.getpass, "getpass", lambda prompt: "   ")

    with pytest.raises(ValueError, match="prompt was empty"):
        shell_assets.add_shell_asset("env", "API_TOKEN", value="super-secret", secret=True)


def test_stabilization_secret_preview_and_private_output(tmp_path, monkeypatch):
    _patch_paths(monkeypatch, tmp_path)
    monkeypatch.setenv(shell_assets.SECRET_KEY_ENV, "test-passphrase")
    shell_assets.add_shell_asset("env", "API_TOKEN", value="private-fixture-token", secret=True)
    preview = shell_assets.render_shell_assets("host1", "user", write=False)
    assert "private-fixture-token" not in repr(preview)
    result = shell_assets.render_shell_assets("host1", "user", write=True)
    path = tmp_path / "generated-assets" / "host1" / "user" / "common-exports.sh"
    assert "private-fixture-token" in path.read_text()
    assert path.stat().st_mode & 0o777 == 0o600
    assert "private-fixture-token" not in repr(result)
    path.chmod(0o644)
    shell_assets.render_shell_assets("host1", "user", write=True)
    assert path.stat().st_mode & 0o777 == 0o600
