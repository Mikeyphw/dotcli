from __future__ import annotations

import errno
import stat
import sys
from pathlib import Path

import pytest

from dotcli import bin_manager, completion_manager, config_io
from dotcli.services import symlinks
from dotcli.services.symlinks import (
    SymlinkSpec,
    apply_symlink_plan,
    load_tracked_records,
)


def _patch_bin_paths(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple[Path, Path, Path]:
    dotfiles = tmp_path / "dotfiles"
    manifest = dotfiles / "bin" / "binaries.yaml"
    completions_manifest = dotfiles / "bin" / "completions.yaml"
    (dotfiles / "common" / "bin").mkdir(parents=True)
    (dotfiles / "common" / "completions").mkdir(parents=True)
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text("binaries: {}\n", encoding="utf-8")
    completions_manifest.write_text("completions: {}\n", encoding="utf-8")

    monkeypatch.setattr(bin_manager, "DOTFILES_DIR", dotfiles)
    monkeypatch.setattr(bin_manager, "DOTCLI_DIR", tmp_path)
    monkeypatch.setattr(bin_manager, "binaries_file", lambda: manifest)
    monkeypatch.setattr(completion_manager, "DOTFILES_DIR", dotfiles)
    monkeypatch.setattr(completion_manager, "DOTCLI_DIR", tmp_path)
    monkeypatch.setattr(completion_manager, "binaries_file", lambda: manifest)
    monkeypatch.setattr(completion_manager, "completions_file", lambda: completions_manifest)
    monkeypatch.setattr(bin_manager.completions, "DOTFILES_DIR", dotfiles)
    monkeypatch.setattr(bin_manager.completions, "DOTCLI_DIR", tmp_path)
    monkeypatch.setattr(bin_manager.completions, "binaries_file", lambda: manifest)
    monkeypatch.setattr(bin_manager.completions, "completions_file", lambda: completions_manifest)
    monkeypatch.setattr(bin_manager, "backup_binary", lambda name, include_git_safety=True: {"backup_local": "noop"})
    return dotfiles, manifest, completions_manifest


def _shared_binary_manifest() -> str:
    return """
binaries:
  one:
    enabled: true
    scope: common
    source_path: common/bin/shared
    target_name: one
    description: first shared owner
    kind: script
    interpreter: bash
  two:
    enabled: true
    scope: common
    source_path: common/bin/shared
    target_name: two
    description: second shared owner
    kind: script
    interpreter: bash
""".lstrip()


def test_legacy_config_migration_rolls_back_when_backup_fails(tmp_path, monkeypatch):
    yaml_path = tmp_path / "hosts.yaml"
    legacy_path = tmp_path / "hosts.json"
    legacy_payload = '{"host1":{"enabled":true}}'
    legacy_path.write_text(legacy_payload, encoding="utf-8")

    def fail_backup(path: Path, *, transaction=None) -> Path:
        raise OSError("backup failed after yaml write")

    monkeypatch.setattr(config_io, "_backup_legacy_file", fail_backup)

    with pytest.raises(OSError, match="backup failed"):
        config_io.migrate_legacy_config(yaml_path, [legacy_path])

    assert legacy_path.read_text(encoding="utf-8") == legacy_payload
    assert not yaml_path.exists()
    assert list(tmp_path.glob("hosts.json.migrated*.bak")) == []


def test_symlink_apply_rolls_back_target_parent_tracking_and_chmod(tmp_path, monkeypatch):
    source = tmp_path / "dotfiles" / "common" / "bin" / "tool"
    source.parent.mkdir(parents=True)
    source.write_text("#!/usr/bin/env bash\necho hi\n", encoding="utf-8")
    source.chmod(0o644)
    original_mode = stat.S_IMODE(source.stat().st_mode)
    target = tmp_path / "home" / ".local" / "bin" / "tool"
    tracking_base = tmp_path / "tracking"
    spec = SymlinkSpec(
        host="workstation",
        scope="common",
        rel_path="bin/tool",
        source=source,
        target=target,
        file_type="file",
        executable=True,
        executable_hint=True,
    )

    def fail_dump(path: Path, data: object) -> None:
        raise OSError("tracking write failed")

    monkeypatch.setattr(symlinks, "dump_json", fail_dump)

    result = apply_symlink_plan(
        {"workstation": [spec]},
        tracking_base=tracking_base,
        dry_run=False,
        force=False,
    )

    assert result["ok"] is False
    assert "tracking write failed" in result["errors"][0]["error"]
    assert stat.S_IMODE(source.stat().st_mode) == original_mode
    assert not target.exists()
    assert not target.is_symlink()
    assert not (tmp_path / "home").exists()
    assert not tracking_base.exists()


def test_symlink_shared_ownership_release_keeps_physical_target(tmp_path):
    source = tmp_path / "dotfiles" / "common" / "gitconfig"
    source.parent.mkdir(parents=True)
    source.write_text("[user]\n", encoding="utf-8")
    target = tmp_path / "home" / ".gitconfig"
    target.parent.mkdir(parents=True)
    target.symlink_to(source)
    tracking_base = tmp_path / "tracking"
    tracking_base.mkdir()
    payload = {
        "version": 2,
        "links": [{"target": str(target), "source": str(source), "type": "symlink"}],
    }
    symlinks.dump_json(tracking_base / "laptop_symlinks.json", payload)
    symlinks.dump_json(tracking_base / "desktop_symlinks.json", payload)

    result = apply_symlink_plan(
        {"laptop": []},
        tracking_base=tracking_base,
        dry_run=False,
        force=False,
    )

    assert result["ok"] is True
    assert target.is_symlink()
    assert target.resolve() == source.resolve()
    assert load_tracked_records(tracking_base, "laptop") == {}
    assert str(target) in load_tracked_records(tracking_base, "desktop")
    assert result["removed"][0]["reason"] == "released-shared-ownership"


def test_symlink_plan_rejects_same_target_with_different_selected_sources(tmp_path):
    target = tmp_path / "home" / ".profile"
    source_a = tmp_path / "dotfiles" / "common" / "profile"
    source_b = tmp_path / "dotfiles" / "work" / "profile"
    source_a.parent.mkdir(parents=True)
    source_b.parent.mkdir(parents=True)
    source_a.write_text("a", encoding="utf-8")
    source_b.write_text("b", encoding="utf-8")
    specs = {
        "laptop": [
            SymlinkSpec("laptop", "common", "profile", source_a, target, "file", False, False)
        ],
        "desktop": [
            SymlinkSpec("desktop", "desktop", "profile", source_b, target, "file", False, False)
        ],
    }

    result = apply_symlink_plan(specs, tracking_base=tmp_path / "tracking", dry_run=False, force=False)

    assert result["ok"] is False
    assert result["created"] == []
    assert not target.exists()
    assert "same target" in result["errors"][0]["error"]


def test_shared_binary_remove_only_drops_logical_owner(tmp_path, monkeypatch):
    dotfiles, manifest, completions_manifest = _patch_bin_paths(monkeypatch, tmp_path)
    shared = dotfiles / "common" / "bin" / "shared"
    shared.write_text("#!/usr/bin/env bash\necho shared\n", encoding="utf-8")
    shared.chmod(0o755)
    manifest.write_text(_shared_binary_manifest(), encoding="utf-8")
    completions_manifest.write_text("completions: {}\n", encoding="utf-8")

    result = bin_manager.remove_binary("one")
    data = bin_manager.load_binaries_manifest()

    assert shared.exists()
    assert set(data["binaries"]) == {"two"}
    assert result["shared_source_owners"] == ["two"]


def test_shared_binary_source_blocks_rename_and_move(tmp_path, monkeypatch):
    dotfiles, manifest, completions_manifest = _patch_bin_paths(monkeypatch, tmp_path)
    shared = dotfiles / "common" / "bin" / "shared"
    shared.write_text("#!/usr/bin/env bash\necho shared\n", encoding="utf-8")
    shared.chmod(0o755)
    manifest.write_text(_shared_binary_manifest(), encoding="utf-8")
    completions_manifest.write_text("completions: {}\n", encoding="utf-8")

    with pytest.raises(ValueError, match="also owned by: two"):
        bin_manager.rename_binary("one", "renamed")
    with pytest.raises(ValueError, match="also owned by: two"):
        bin_manager.move_binary("one", scope="host", host="workstation")

    data = bin_manager.load_binaries_manifest()
    assert set(data["binaries"]) == {"one", "two"}
    assert shared.exists()


def test_binary_bulk_toggle_validates_all_names_before_persisting(tmp_path, monkeypatch):
    _dotfiles, manifest, _completions_manifest = _patch_bin_paths(monkeypatch, tmp_path)
    manifest.write_text(
        """
binaries:
  alpha:
    enabled: true
    scope: common
    source_path: common/bin/alpha
    target_name: alpha
    kind: script
  beta:
    enabled: false
    scope: common
    source_path: common/bin/beta
    target_name: beta
    kind: script
""".lstrip(),
        encoding="utf-8",
    )
    before = manifest.read_text(encoding="utf-8")

    with pytest.raises(ValueError, match="missing"):
        bin_manager.set_binaries_enabled(["alpha", "missing"], toggle=True)

    assert manifest.read_text(encoding="utf-8") == before


def test_completion_bulk_toggle_validates_all_names_before_persisting(tmp_path, monkeypatch):
    _dotfiles, _manifest, completions_manifest = _patch_bin_paths(monkeypatch, tmp_path)
    completions_manifest.write_text(
        """
completions:
  alpha:
    enabled: true
    scope: common
    target_name: alpha
    source_path: common/completions/_alpha
    kind: zsh
  beta:
    enabled: false
    scope: common
    target_name: beta
    source_path: common/completions/_beta
    kind: zsh
""".lstrip(),
        encoding="utf-8",
    )
    before = completions_manifest.read_text(encoding="utf-8")

    with pytest.raises(ValueError, match="missing"):
        completion_manager.set_completions_enabled(["alpha", "missing"], toggle=True)

    assert completions_manifest.read_text(encoding="utf-8") == before


def test_render_zsh_rolls_back_context_batch_when_final_write_fails(tmp_path, monkeypatch):
    from dotcli import shell_assets, zsh
    from tests.test_zsh import _write_dotclirc, _write_hosts, _write_plugins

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
    (dotfiles / "testhost" / "home_sourcing" / "aliases.sh").write_text("# host aliases\n", encoding="utf-8")
    (dotfiles / "testhost" / "home_sourcing" / "exports.sh").write_text("# host exports\n", encoding="utf-8")
    (dotfiles / "testhost" / "home_sourcing" / "functions.sh").write_text("# host functions\n", encoding="utf-8")
    _write_dotclirc(config)
    _write_plugins(plugins)
    _write_hosts(hosts)
    generated.mkdir()
    (generated / "current.zsh").write_text("old-current\n", encoding="utf-8")
    (generated / "zshrc").write_text("old-zshrc\n", encoding="utf-8")

    monkeypatch.setattr(zsh, "config_file", lambda: config)
    monkeypatch.setattr(zsh, "legacy_config_files", list)
    monkeypatch.setattr(zsh, "hosts_file", lambda: hosts)
    monkeypatch.setattr(zsh, "legacy_hosts_files", list)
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

    assets = tmp_path / "assets"
    monkeypatch.setattr(shell_assets, "generated_shell_assets_dir", lambda: assets)
    original_write_text = zsh.atomic_write_text

    def fail_zshrc_write(path: Path, data: str, *args: object, **kwargs: object) -> None:
        if path.name == "zshrc":
            (generated / "unrelated.txt").write_text("keep")
            raise OSError("final zsh dispatch write failed")
        original_write_text(path, data, *args, **kwargs)

    monkeypatch.setattr(zsh, "atomic_write_text", fail_zshrc_write)

    with pytest.raises(OSError, match="final zsh dispatch"):
        zsh.render_zsh("testhost", dry_run=False)

    assert (generated / "current.zsh").read_text(encoding="utf-8") == "old-current\n"
    assert (generated / "zshrc").read_text(encoding="utf-8") == "old-zshrc\n"
    assert not (generated / "ctx-user.zsh").exists()
    assert not assets.exists()
    assert (generated / "unrelated.txt").read_text() == "keep"


def _require_hardlink_fixture(alias: Path, target: Path) -> None:
    """Skip only the extra hard-link assertion when the API is unavailable."""
    try:
        alias.hardlink_to(target)
    except NotImplementedError:
        # Python 3.13+ pathlib.UnsupportedOperation is a NotImplementedError,
        # not OSError. Android builds can omit os.link altogether.
        pytest.skip("Python runtime does not implement hard links; inode-and-siblings regression remains mandatory")
    except OSError as exc:
        is_android = sys.platform == "android" or "/com.termux/" in sys.executable
        if is_android and exc.errno in (errno.EACCES, errno.EPERM, errno.EOPNOTSUPP, errno.ENOSYS):
            pytest.skip(f"Android filesystem denies hardlink fixture (errno {exc.errno}); inode-and-siblings regression remains mandatory")
        raise


def test_hardlink_fixture_missing_python_api(tmp_path, monkeypatch):
    # pathlib.UnsupportedOperation was added in Python 3.13; older versions
    # use NotImplementedError. Exercise the exact exception when available.
    import pathlib

    unavailable = getattr(pathlib, "UnsupportedOperation", NotImplementedError)

    def unavailable_hardlink(self, target):
        raise unavailable("hardlink_to unsupported on this system")

    monkeypatch.setattr(Path, "hardlink_to", unavailable_hardlink)
    with pytest.raises(pytest.skip.Exception, match="does not implement hard links"):
        _require_hardlink_fixture(tmp_path / "alias", tmp_path / "target")


@pytest.mark.parametrize("failure_errno", [errno.EIO, errno.ENOENT, errno.EEXIST])
def test_hardlink_fixture_unexpected_errors_are_not_skipped(tmp_path, monkeypatch, failure_errno):
    def failed_hardlink(self, target):
        raise OSError(failure_errno, "unexpected failure")

    monkeypatch.setattr(Path, "hardlink_to", failed_hardlink)
    with pytest.raises(OSError) as caught:
        _require_hardlink_fixture(tmp_path / "alias", tmp_path / "target")
    assert caught.value.errno == failure_errno


@pytest.mark.parametrize("with_hardlink", [False, True], ids=["inode-and-siblings", "hardlink-identity"])
def test_failed_symlink_apply_preserves_unrelated_files_and_original_inode(tmp_path, monkeypatch, with_hardlink):
    import socket

    source = tmp_path / "source"
    source.write_text("new")
    home = tmp_path / "home"
    home.mkdir()
    target = home / "profile"
    target.write_text("original")
    alias = home / "hardlink"
    if with_hardlink:
        _require_hardlink_fixture(alias, target)
    original = target.stat().st_ino
    spec = SymlinkSpec("host", "common", "profile", source, target, "file", False, False)

    def fail_dump(path, data):
        (home / "unrelated-new").write_text("keep")
        raise OSError("injected failure")

    monkeypatch.setattr(symlinks, "dump_json", fail_dump)
    # AF_UNIX paths are bounded to 108 bytes on Linux, and Android temp
    # roots are much longer than the ordinary hosted /tmp path.
    monkeypatch.chdir(home)
    with socket.socket(socket.AF_UNIX) as sock:
        sock.bind("socket")
        result = apply_symlink_plan({"host": [spec]}, tracking_base=tmp_path / "tracking", dry_run=False, force=True)
        assert not result["ok"]
        assert "injected failure" in result["errors"][0]["error"]
        assert target.read_text() == "original"
        assert target.stat().st_ino == original
        if with_hardlink:
            assert alias.stat().st_ino == original
            assert alias.read_text() == "original"
        assert (home / "unrelated-new").read_text() == "keep"
        assert stat.S_ISSOCK((home / "socket").stat().st_mode)
        assert not list(home.glob("profile.backup-*"))
