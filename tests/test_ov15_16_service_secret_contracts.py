from __future__ import annotations

import inspect
from pathlib import Path
from types import SimpleNamespace

import pytest

from dotcli import bin_manager, completion_manager, shell_assets, zsh
from dotcli.cli import bindings
from dotcli.config_validation import validate_env_config
from dotcli.services import binaries, completions
from dotcli.services import shell_assets as shell_service
from dotcli.services import zsh as zsh_service


def _signature_shape(func):
    return [
        (name, parameter.kind, parameter.default)
        for name, parameter in inspect.signature(func).parameters.items()
    ]


@pytest.mark.parametrize(
    ("manager", "service"),
    [
        (bin_manager.add_binary, binaries.add_binary),
        (bin_manager.add_completion_only, binaries.add_completion_only),
        (bin_manager.import_binary, binaries.import_binary),
        (bin_manager.move_binary, binaries.move_binary),
        (bin_manager.sync_completion, binaries.sync_completion),
        (bin_manager.edit_binary_targets, binaries.edit_binary_targets),
        (
            completion_manager.find_completion_for_binary,
            completions.find_completion_for_binary,
        ),
        (completion_manager.add_completion, completions.add_completion),
        (completion_manager.move_completion, completions.move_completion),
        (
            completion_manager.set_completion_enabled,
            completions.set_completion_enabled,
        ),
        (completion_manager.relink_completion, completions.relink_completion),
        (completion_manager.completion_doctor, completions.completion_doctor),
        (shell_assets.add_shell_asset, shell_service.add_shell_asset),
        (shell_assets.move_shell_asset, shell_service.move_shell_asset),
        (
            shell_assets.set_shell_asset_enabled,
            shell_service.set_shell_asset_enabled,
        ),
        (zsh.set_plugin_enabled, zsh_service.set_plugin_enabled),
        (zsh.set_tool_enabled, zsh_service.set_tool_enabled),
    ],
)
def test_ov15_service_signature_shape_matches_manager(manager, service):
    assert _signature_shape(service) == _signature_shape(manager)


def test_ov15_production_cli_mutations_use_services():
    assert bindings.add_binary is binaries.add_binary
    assert bindings.move_binary is binaries.move_binary
    assert bindings.add_completion is completions.add_completion
    assert bindings.move_completion is completions.move_completion
    assert bindings.add_shell_asset is shell_service.add_shell_asset
    assert bindings.move_shell_asset is shell_service.move_shell_asset
    assert bindings.set_plugin_enabled is zsh_service.set_plugin_enabled
    assert bindings.set_tool_enabled is zsh_service.set_tool_enabled


def test_ov15_programmer_type_error_is_not_mapped_to_validation(monkeypatch):
    def broken(name, **kwargs):
        raise TypeError("implementation signature bug")

    monkeypatch.setattr(binaries.legacy_bins, "add_binary", broken)
    with pytest.raises(TypeError, match="implementation signature bug"):
        binaries.add_binary("fd")


def _patch_shell_paths(monkeypatch, tmp_path: Path) -> Path:
    dotfiles = tmp_path / "dotfiles"
    (dotfiles / "common" / "sourcing").mkdir(parents=True)
    (dotfiles / "host1" / "home_sourcing").mkdir(parents=True)
    (dotfiles / "bin").mkdir(parents=True)
    monkeypatch.setattr(shell_assets, "DOTFILES_DIR", dotfiles)
    monkeypatch.setattr(
        shell_assets,
        "aliases_file",
        lambda: dotfiles / "bin" / "aliases.yaml",
    )
    monkeypatch.setattr(
        shell_assets,
        "env_file",
        lambda: dotfiles / "bin" / "env.yaml",
    )
    monkeypatch.setattr(
        shell_assets,
        "functions_file",
        lambda: dotfiles / "bin" / "functions.yaml",
    )
    monkeypatch.setattr(
        shell_assets,
        "env_secrets_file",
        lambda: dotfiles / "bin" / "env.secrets.yaml.openssl",
    )
    monkeypatch.setattr(
        shell_assets,
        "generated_shell_assets_dir",
        lambda: tmp_path / "generated-assets",
    )
    return dotfiles


def test_ov16_duplicate_secret_ref_ownership_is_rejected(tmp_path):
    data = {
        "env": {
            "A": {
                "name": "A",
                "scope": "common",
                "enabled": True,
                "secret_ref": "shared",
            },
            "B": {
                "name": "B",
                "scope": "common",
                "enabled": True,
                "secret_ref": "shared",
            },
        }
    }
    with pytest.raises(ValueError, match="owned by both"):
        validate_env_config(data, tmp_path / "env.yaml")


def test_ov16_add_secret_manifest_failure_rolls_back_store(
    tmp_path, monkeypatch
):
    _patch_shell_paths(monkeypatch, tmp_path)
    monkeypatch.setenv(shell_assets.SECRET_KEY_ENV, "test-passphrase")
    store = shell_assets.env_secrets_file()

    original_save = shell_assets._save_manifest_for_kind

    def fail_manifest(kind, data):
        if kind == "env":
            raise OSError("manifest write failed")
        return original_save(kind, data)

    monkeypatch.setattr(shell_assets, "_save_manifest_for_kind", fail_manifest)
    with pytest.raises(OSError, match="manifest write failed"):
        shell_assets.add_shell_asset(
            "env",
            "API_TOKEN",
            value="secret",
            secret=True,
        )

    assert not store.exists()
    assert not shell_assets.env_file().exists()


def test_ov16_wrong_key_cannot_overwrite_existing_secret_store(
    tmp_path, monkeypatch
):
    _patch_shell_paths(monkeypatch, tmp_path)
    store = shell_assets.env_secrets_file()
    monkeypatch.setenv(shell_assets.SECRET_KEY_ENV, "correct-key")
    shell_assets.save_env_secrets({"token": "one"})
    before = store.read_bytes()

    monkeypatch.setenv(shell_assets.SECRET_KEY_ENV, "wrong-key")
    with pytest.raises(ValueError, match="Failed to decrypt"):
        shell_assets.save_env_secrets({"token": "two"})

    assert store.read_bytes() == before


def test_ov16_missing_key_migration_preserves_secret_source_line(
    tmp_path, monkeypatch
):
    dotfiles = _patch_shell_paths(monkeypatch, tmp_path)
    monkeypatch.delenv(shell_assets.SECRET_KEY_ENV, raising=False)
    monkeypatch.setattr(shell_assets.sys.stdin, "isatty", lambda: False)
    monkeypatch.setattr(shell_assets.sys.stderr, "isatty", lambda: False)
    source = dotfiles / "common" / "sourcing" / "exports.sh"
    source.write_text(
        'export API_TOKEN="top-secret"\nexport EDITOR="nvim"\n',
        encoding="utf-8",
    )

    result = shell_assets.migrate_shell_assets()

    text = source.read_text(encoding="utf-8")
    assert 'export API_TOKEN="top-secret"' in text
    assert result["imported"]["secret_refs"] == 0
    env_data = shell_assets.load_env_manifest()
    assert env_data["env"]["EDITOR"]["value"] == '"nvim"'
    assert "API_TOKEN" not in env_data["env"]


def test_ov16_wrong_key_migration_preserves_sources_and_store(
    tmp_path, monkeypatch
):
    dotfiles = _patch_shell_paths(monkeypatch, tmp_path)
    source = dotfiles / "common" / "sourcing" / "exports.sh"
    source.write_text('export API_TOKEN="new-secret"\n', encoding="utf-8")

    monkeypatch.setenv(shell_assets.SECRET_KEY_ENV, "correct-key")
    shell_assets.save_env_secrets({"existing": "old-secret"})
    store = shell_assets.env_secrets_file()
    source_before = source.read_bytes()
    store_before = store.read_bytes()

    monkeypatch.setenv(shell_assets.SECRET_KEY_ENV, "wrong-key")
    with pytest.raises(ValueError, match="Failed to decrypt"):
        shell_assets.migrate_shell_assets()

    assert source.read_bytes() == source_before
    assert store.read_bytes() == store_before


def test_ov16_render_without_key_preserves_known_good_output(
    tmp_path, monkeypatch
):
    _patch_shell_paths(monkeypatch, tmp_path)
    monkeypatch.setenv(shell_assets.SECRET_KEY_ENV, "correct-key")
    shell_assets.add_shell_asset(
        "env",
        "API_TOKEN",
        value="top-secret",
        secret=True,
    )
    shell_assets.render_shell_assets("host1", "user", write=True)
    output = (
        tmp_path
        / "generated-assets"
        / "host1"
        / "user"
        / "common-exports.sh"
    )
    before = output.read_bytes()

    monkeypatch.delenv(shell_assets.SECRET_KEY_ENV, raising=False)
    monkeypatch.setattr(shell_assets.sys.stdin, "isatty", lambda: False)
    monkeypatch.setattr(shell_assets.sys.stderr, "isatty", lambda: False)
    with pytest.raises(ValueError, match="required to decrypt"):
        shell_assets.render_shell_assets("host1", "user", write=True)

    assert output.read_bytes() == before


def test_ov16_secret_store_encrypt_failure_preserves_previous_bytes(
    tmp_path, monkeypatch
):
    _patch_shell_paths(monkeypatch, tmp_path)
    monkeypatch.setenv(shell_assets.SECRET_KEY_ENV, "correct-key")
    shell_assets.save_env_secrets({"token": "before"})
    store = shell_assets.env_secrets_file()
    before = store.read_bytes()
    real_run = shell_assets.subprocess.run

    def selective_run(argv, **kwargs):
        if "-d" not in argv:
            return SimpleNamespace(returncode=1, stderr="encrypt failed", stdout="")
        return real_run(argv, **kwargs)

    monkeypatch.setattr(shell_assets.subprocess, "run", selective_run)
    with pytest.raises(ValueError, match="encrypt failed"):
        shell_assets.save_env_secrets({"token": "after"})

    assert store.read_bytes() == before


def test_ov16_migration_manifest_failure_rolls_back_source_rewrites(
    tmp_path, monkeypatch
):
    dotfiles = _patch_shell_paths(monkeypatch, tmp_path)
    source = dotfiles / "common" / "sourcing" / "aliases.sh"
    source.write_text("alias gs='git status'\n", encoding="utf-8")
    before = source.read_bytes()
    original = shell_assets.save_env_manifest

    def fail_env(data, path=None):
        raise OSError("late manifest failure")

    monkeypatch.setattr(shell_assets, "save_env_manifest", fail_env)
    with pytest.raises(OSError, match="late manifest failure"):
        shell_assets.migrate_shell_assets()

    assert source.read_bytes() == before
    monkeypatch.setattr(shell_assets, "save_env_manifest", original)
