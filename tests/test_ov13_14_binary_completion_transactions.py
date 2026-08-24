from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from dotcli import bin_manager, completion_manager
from dotcli.config_io import dump_yaml, load_yaml


def _patch_paths(monkeypatch, tmp_path: Path):
    dotfiles = tmp_path / "dotfiles"
    (dotfiles / "common" / "bin").mkdir(parents=True)
    (dotfiles / "common" / "completions").mkdir(parents=True)
    manifest_dir = dotfiles / "bin"
    manifest_dir.mkdir(parents=True)
    binaries_manifest = manifest_dir / "binaries.yaml"
    completions_manifest = manifest_dir / "completions.yaml"
    dump_yaml(binaries_manifest, {"binaries": {}})
    dump_yaml(completions_manifest, {"completions": {}})

    monkeypatch.setattr(bin_manager, "DOTFILES_DIR", dotfiles)
    monkeypatch.setattr(bin_manager, "DOTCLI_DIR", tmp_path)
    monkeypatch.setattr(bin_manager, "binaries_file", lambda: binaries_manifest)
    monkeypatch.setattr(
        bin_manager, "backup_dir", lambda kind: tmp_path / "backups" / kind
    )
    monkeypatch.setattr(
        bin_manager, "_create_git_safety_branch", lambda name: f"backup/{name}"
    )

    monkeypatch.setattr(completion_manager, "DOTFILES_DIR", dotfiles)
    monkeypatch.setattr(completion_manager, "DOTCLI_DIR", tmp_path)
    monkeypatch.setattr(
        completion_manager, "binaries_file", lambda: binaries_manifest
    )
    monkeypatch.setattr(
        completion_manager, "completions_file", lambda: completions_manifest
    )
    completion_manager._invalidate_completion_caches()
    return dotfiles, binaries_manifest, completions_manifest


def _binary_entry(path: Path, name: str) -> dict:
    data = load_yaml(path)
    return dict(data["binaries"][name])


def _completion_entry(path: Path, name: str) -> dict:
    data = load_yaml(path)
    return dict(data["completions"][name])


def test_ov13_backups_created_in_same_second_are_unique(tmp_path, monkeypatch):
    _patch_paths(monkeypatch, tmp_path)
    bin_manager.add_binary("tool", interpreter="bash")
    monkeypatch.setattr(bin_manager, "_timestamp", lambda: "20260824T120000Z")

    first = bin_manager.backup_binary("tool")
    second = bin_manager.backup_binary("tool")

    assert first["backup_path"] != second["backup_path"]
    assert first["backup_path"].is_dir()
    assert second["backup_path"].is_dir()


def test_ov13_wrong_binary_restore_is_rejected_before_mutation(tmp_path, monkeypatch):
    dotfiles, _, _ = _patch_paths(monkeypatch, tmp_path)
    bin_manager.add_binary("one", interpreter="bash")
    bin_manager.add_binary("two", interpreter="bash")
    backup = bin_manager.backup_binary("one")
    target = dotfiles / "common" / "bin" / "two"
    target.write_text("two-current\n", encoding="utf-8")

    with pytest.raises(ValueError, match="belongs to binary 'one'"):
        bin_manager.restore_binary("two", backup["backup_path"])

    assert target.read_text(encoding="utf-8") == "two-current\n"


@pytest.mark.parametrize("absolute", [False, True])
def test_ov13_symlink_binary_round_trip_preserves_link_type(
    tmp_path, monkeypatch, absolute
):
    dotfiles, _, _ = _patch_paths(monkeypatch, tmp_path)
    bin_manager.add_binary("linked", interpreter="bash")
    target = dotfiles / "common" / "bin" / "linked"
    target.unlink()
    backing = dotfiles / "common" / "bin" / "real-tool"
    backing.write_text("real\n", encoding="utf-8")
    link_target = str(backing) if absolute else "real-tool"
    target.symlink_to(link_target)

    backup = bin_manager.backup_binary("linked")
    target.unlink()
    target.write_text("replaced\n", encoding="utf-8")

    bin_manager.restore_binary("linked", backup["backup_path"])

    assert target.is_symlink()
    assert os.readlink(target) == link_target


def test_ov13_regular_binary_restore_preserves_mode(tmp_path, monkeypatch):
    dotfiles, _, _ = _patch_paths(monkeypatch, tmp_path)
    bin_manager.add_binary("mode-tool", interpreter="bash")
    target = dotfiles / "common" / "bin" / "mode-tool"
    target.write_text("before\n", encoding="utf-8")
    target.chmod(0o751)
    backup = bin_manager.backup_binary("mode-tool")
    target.write_text("after\n", encoding="utf-8")
    target.chmod(0o600)

    bin_manager.restore_binary("mode-tool", backup["backup_path"])

    assert target.read_text(encoding="utf-8") == "before\n"
    assert stat.S_IMODE(target.stat().st_mode) == 0o751


def test_ov13_paired_completion_manifest_and_payload_restore(tmp_path, monkeypatch):
    dotfiles, binaries_manifest, completions_manifest = _patch_paths(
        monkeypatch, tmp_path
    )
    bin_manager.add_binary("paired", interpreter="bash", with_completion=True)
    binary_path = dotfiles / "common" / "bin" / "paired"
    completion_path = dotfiles / "common" / "completions" / "_paired"
    binary_path.write_text("binary-before\n", encoding="utf-8")
    completion_path.write_text("#compdef paired\n# before\n", encoding="utf-8")
    backup = bin_manager.backup_binary("paired")

    completion_manager.remove_completion("paired")
    binary_path.write_text("binary-after\n", encoding="utf-8")
    assert not completion_path.exists()

    bin_manager.restore_binary("paired", backup["backup_path"])

    assert binary_path.read_text(encoding="utf-8") == "binary-before\n"
    assert completion_path.read_text(encoding="utf-8") == "#compdef paired\n# before\n"
    assert _binary_entry(binaries_manifest, "paired")["completion_name"] == "paired"
    assert _completion_entry(completions_manifest, "paired")["binary"] == "paired"


def test_ov13_missing_paired_payload_fails_before_restore(tmp_path, monkeypatch):
    dotfiles, _, _ = _patch_paths(monkeypatch, tmp_path)
    bin_manager.add_binary("paired", interpreter="bash", with_completion=True)
    completion_path = dotfiles / "common" / "completions" / "_paired"
    backup = bin_manager.backup_binary("paired")
    (backup["backup_path"] / "assets" / "completion").unlink()
    completion_path.write_text("current\n", encoding="utf-8")

    with pytest.raises(ValueError, match="completion payload is missing"):
        bin_manager.restore_binary("paired", backup["backup_path"])

    assert completion_path.read_text(encoding="utf-8") == "current\n"


def test_ov14_add_binary_refuses_unmanaged_destination(tmp_path, monkeypatch):
    dotfiles, binaries_manifest, _ = _patch_paths(monkeypatch, tmp_path)
    destination = dotfiles / "common" / "bin" / "taken"
    destination.write_text("user-data\n", encoding="utf-8")

    with pytest.raises(ValueError, match="unmanaged"):
        bin_manager.add_binary("taken", interpreter="bash")

    assert destination.read_text(encoding="utf-8") == "user-data\n"
    assert load_yaml(binaries_manifest)["binaries"] == {}


def test_ov14_add_binary_with_completion_rolls_back_stub_failure(
    tmp_path, monkeypatch
):
    dotfiles, binaries_manifest, completions_manifest = _patch_paths(
        monkeypatch, tmp_path
    )

    def fail_stub(*args, **kwargs):
        raise OSError("stub failure")

    monkeypatch.setattr(completion_manager, "_write_completion_stub", fail_stub)
    with pytest.raises(OSError, match="stub failure"):
        bin_manager.add_binary("broken", interpreter="bash", with_completion=True)

    assert not (dotfiles / "common" / "bin" / "broken").exists()
    assert not (dotfiles / "common" / "completions" / "_broken").exists()
    assert load_yaml(binaries_manifest)["binaries"] == {}
    assert load_yaml(completions_manifest)["completions"] == {}


def test_ov14_completion_add_rolls_back_manifest_failure(tmp_path, monkeypatch):
    dotfiles, _, completions_manifest = _patch_paths(monkeypatch, tmp_path)

    def fail_save(*args, **kwargs):
        raise OSError("manifest failure")

    monkeypatch.setattr(completion_manager, "save_completions_manifest", fail_save)
    with pytest.raises(OSError, match="manifest failure"):
        completion_manager.add_completion("bad", target_name="bad")

    assert not (dotfiles / "common" / "completions" / "_bad").exists()
    assert load_yaml(completions_manifest)["completions"] == {}


def test_ov14_completion_relationship_is_bidirectional_on_add_remove(
    tmp_path, monkeypatch
):
    _, binaries_manifest, completions_manifest = _patch_paths(monkeypatch, tmp_path)
    bin_manager.add_binary("cmd", interpreter="bash")

    completion_manager.add_completion("cmd-comp", target_name="cmd", binary="cmd")
    assert _binary_entry(binaries_manifest, "cmd")["completion_name"] == "cmd-comp"
    assert _completion_entry(completions_manifest, "cmd-comp")["binary"] == "cmd"

    completion_manager.remove_completion("cmd-comp")
    assert "completion_name" not in _binary_entry(binaries_manifest, "cmd")
    assert load_yaml(completions_manifest)["completions"] == {}


def test_ov14_completion_rename_updates_binary_back_reference(tmp_path, monkeypatch):
    _, binaries_manifest, completions_manifest = _patch_paths(monkeypatch, tmp_path)
    bin_manager.add_binary("cmd", interpreter="bash")
    completion_manager.add_completion("old", target_name="cmd", binary="cmd")

    completion_manager.rename_completion("old", "new")

    assert _binary_entry(binaries_manifest, "cmd")["completion_name"] == "new"
    assert _completion_entry(completions_manifest, "new")["binary"] == "cmd"
    assert "old" not in load_yaml(completions_manifest)["completions"]


def test_ov14_completion_relink_updates_both_binary_owners(tmp_path, monkeypatch):
    _, binaries_manifest, completions_manifest = _patch_paths(monkeypatch, tmp_path)
    bin_manager.add_binary("one", interpreter="bash")
    bin_manager.add_binary("two", interpreter="bash")
    completion_manager.add_completion("shared", target_name="one", binary="one")

    completion_manager.relink_completion("shared", target_name="two", binary="two")

    assert "completion_name" not in _binary_entry(binaries_manifest, "one")
    assert _binary_entry(binaries_manifest, "two")["completion_name"] == "shared"
    assert _completion_entry(completions_manifest, "shared")["binary"] == "two"


def test_ov14_completion_move_refuses_destination_collision(tmp_path, monkeypatch):
    dotfiles, _, _ = _patch_paths(monkeypatch, tmp_path)
    completion_manager.add_completion("move-me", target_name="move-me")
    host_root = dotfiles / "laptop" / "completions"
    host_root.mkdir(parents=True)
    collision = host_root / "_move-me"
    collision.write_text("user\n", encoding="utf-8")

    with pytest.raises(ValueError, match="destination already exists"):
        completion_manager.move_completion("move-me", scope="host", host="laptop")

    assert collision.read_text(encoding="utf-8") == "user\n"
    assert (dotfiles / "common" / "completions" / "_move-me").exists()


def test_ov14_binary_rename_refuses_unmanaged_collision_before_backup(
    tmp_path, monkeypatch
):
    dotfiles, binaries_manifest, _ = _patch_paths(monkeypatch, tmp_path)
    bin_manager.add_binary("old", interpreter="bash")
    collision = dotfiles / "common" / "bin" / "new"
    collision.write_text("user\n", encoding="utf-8")

    with pytest.raises(ValueError, match="destination already exists"):
        bin_manager.rename_binary("old", "new")

    assert (dotfiles / "common" / "bin" / "old").exists()
    assert collision.read_text(encoding="utf-8") == "user\n"
    assert "old" in load_yaml(binaries_manifest)["binaries"]
    assert not (tmp_path / "backups" / "bin" / "old").exists()


def test_ov14_binary_rename_updates_completion_and_preserves_backup_metadata(
    tmp_path, monkeypatch
):
    dotfiles, binaries_manifest, completions_manifest = _patch_paths(
        monkeypatch, tmp_path
    )
    bin_manager.add_binary("old", interpreter="bash", with_completion=True)

    result = bin_manager.rename_binary("old", "new")

    assert not (dotfiles / "common" / "bin" / "old").exists()
    assert (dotfiles / "common" / "bin" / "new").exists()
    assert not (dotfiles / "common" / "completions" / "_old").exists()
    assert (dotfiles / "common" / "completions" / "_new").exists()
    binary = _binary_entry(binaries_manifest, "new")
    completion = _completion_entry(completions_manifest, "old")
    assert binary["completion_name"] == "old"
    assert binary["backup"]["local"] == str(result["backup_path"])
    assert completion["binary"] == "new"
    assert completion["target_name"] == "new"


def test_ov14_binary_rename_rolls_back_late_binary_manifest_failure(
    tmp_path, monkeypatch
):
    dotfiles, binaries_manifest, completions_manifest = _patch_paths(
        monkeypatch, tmp_path
    )
    bin_manager.add_binary("old", interpreter="bash", with_completion=True)
    real_save = bin_manager.save_binaries_manifest
    calls = 0

    def fail_second(data, path=None):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("late binary manifest failure")
        return real_save(data, path)

    monkeypatch.setattr(bin_manager, "save_binaries_manifest", fail_second)
    with pytest.raises(OSError, match="late binary manifest failure"):
        bin_manager.rename_binary("old", "new")

    assert (dotfiles / "common" / "bin" / "old").exists()
    assert not (dotfiles / "common" / "bin" / "new").exists()
    assert (dotfiles / "common" / "completions" / "_old").exists()
    assert not (dotfiles / "common" / "completions" / "_new").exists()
    binary = _binary_entry(binaries_manifest, "old")
    assert binary["backup"]["local"]
    assert _completion_entry(completions_manifest, "old")["binary"] == "old"


def test_ov14_binary_move_moves_paired_completion_and_relationship(
    tmp_path, monkeypatch
):
    dotfiles, binaries_manifest, completions_manifest = _patch_paths(
        monkeypatch, tmp_path
    )
    bin_manager.add_binary("cmd", interpreter="bash", with_completion=True)

    bin_manager.move_binary("cmd", scope="host", host="laptop")

    assert not (dotfiles / "common" / "bin" / "cmd").exists()
    assert (dotfiles / "laptop" / "bin" / "cmd").exists()
    assert not (dotfiles / "common" / "completions" / "_cmd").exists()
    assert (dotfiles / "laptop" / "completions" / "_cmd").exists()
    binary = _binary_entry(binaries_manifest, "cmd")
    completion = _completion_entry(completions_manifest, "cmd")
    assert binary["scope"] == "host" and binary["host"] == "laptop"
    assert completion["scope"] == "host" and completion["host"] == "laptop"
    assert completion["binary"] == "cmd"


def test_ov14_binary_move_refuses_destination_collision(tmp_path, monkeypatch):
    dotfiles, _, _ = _patch_paths(monkeypatch, tmp_path)
    bin_manager.add_binary("cmd", interpreter="bash")
    destination = dotfiles / "laptop" / "bin" / "cmd"
    destination.parent.mkdir(parents=True)
    destination.write_text("user\n", encoding="utf-8")

    with pytest.raises(ValueError, match="destination already exists"):
        bin_manager.move_binary("cmd", scope="host", host="laptop")

    assert destination.read_text(encoding="utf-8") == "user\n"
    assert (dotfiles / "common" / "bin" / "cmd").exists()


def test_ov14_remove_binary_rolls_back_completion_manifest_failure(
    tmp_path, monkeypatch
):
    dotfiles, binaries_manifest, completions_manifest = _patch_paths(
        monkeypatch, tmp_path
    )
    bin_manager.add_binary("cmd", interpreter="bash", with_completion=True)
    real_save = completion_manager.save_completions_manifest

    def fail_save(*args, **kwargs):
        raise OSError("completion save failure")

    monkeypatch.setattr(completion_manager, "save_completions_manifest", fail_save)
    with pytest.raises(OSError, match="completion save failure"):
        bin_manager.remove_binary("cmd")

    assert (dotfiles / "common" / "bin" / "cmd").exists()
    assert (dotfiles / "common" / "completions" / "_cmd").exists()
    assert _binary_entry(binaries_manifest, "cmd")["backup"]["local"]
    assert _completion_entry(completions_manifest, "cmd")["binary"] == "cmd"
    monkeypatch.setattr(completion_manager, "save_completions_manifest", real_save)


def test_ov14_legacy_completion_collision_is_rejected_without_mutation(
    tmp_path, monkeypatch
):
    dotfiles, binaries_manifest, completions_manifest = _patch_paths(
        monkeypatch, tmp_path
    )
    legacy_path = "common/completions/_cmd"
    dump_yaml(
        binaries_manifest,
        {
            "binaries": {
                "cmd": {
                    "enabled": True,
                    "scope": "common",
                    "source_path": "common/bin/cmd",
                    "target_name": "cmd",
                    "kind": "script",
                    "completion": {
                        "enabled": True,
                        "path": legacy_path,
                        "kind": "zsh",
                    },
                }
            }
        },
    )
    dump_yaml(
        completions_manifest,
        {
            "completions": {
                "cmd": {
                    "enabled": True,
                    "scope": "common",
                    "target_name": "other",
                    "source_path": "common/completions/_other",
                    "kind": "zsh",
                }
            }
        },
    )
    before_binaries = binaries_manifest.read_bytes()
    before_completions = completions_manifest.read_bytes()
    completion_manager._invalidate_completion_caches()

    with pytest.raises(ValueError, match="migration collision"):
        completion_manager.load_completions_manifest()

    assert binaries_manifest.read_bytes() == before_binaries
    assert completions_manifest.read_bytes() == before_completions


def test_ov13_restore_rolls_back_if_manifest_commit_fails(tmp_path, monkeypatch):
    dotfiles, binaries_manifest, completions_manifest = _patch_paths(
        monkeypatch, tmp_path
    )
    bin_manager.add_binary("paired", interpreter="bash", with_completion=True)
    binary_path = dotfiles / "common" / "bin" / "paired"
    completion_path = dotfiles / "common" / "completions" / "_paired"
    binary_path.write_text("backup-binary\n", encoding="utf-8")
    completion_path.write_text("backup-completion\n", encoding="utf-8")
    backup = bin_manager.backup_binary("paired")
    binary_path.write_text("current-binary\n", encoding="utf-8")
    completion_path.write_text("current-completion\n", encoding="utf-8")
    before_binaries = binaries_manifest.read_bytes()
    before_completions = completions_manifest.read_bytes()

    def fail_save(*args, **kwargs):
        raise OSError("restore manifest failure")

    monkeypatch.setattr(completion_manager, "save_completions_manifest", fail_save)
    with pytest.raises(OSError, match="restore manifest failure"):
        bin_manager.restore_binary("paired", backup["backup_path"])

    assert binary_path.read_text(encoding="utf-8") == "current-binary\n"
    assert completion_path.read_text(encoding="utf-8") == "current-completion\n"
    assert binaries_manifest.read_bytes() == before_binaries
    assert completions_manifest.read_bytes() == before_completions


def test_ov14_completion_relink_rolls_back_if_binary_manifest_commit_fails(
    tmp_path, monkeypatch
):
    dotfiles, binaries_manifest, completions_manifest = _patch_paths(
        monkeypatch, tmp_path
    )
    bin_manager.add_binary("one", interpreter="bash")
    bin_manager.add_binary("two", interpreter="bash")
    completion_manager.add_completion("shared", target_name="one", binary="one")
    old_path = dotfiles / "common" / "completions" / "_one"
    new_path = dotfiles / "common" / "completions" / "_two"
    before_binaries = binaries_manifest.read_bytes()
    before_completions = completions_manifest.read_bytes()

    def fail_save(*args, **kwargs):
        raise OSError("binary relationship failure")

    monkeypatch.setattr(
        completion_manager, "_save_binaries_for_relationships", fail_save
    )
    with pytest.raises(OSError, match="binary relationship failure"):
        completion_manager.relink_completion(
            "shared", target_name="two", binary="two"
        )

    assert old_path.exists()
    assert not new_path.exists()
    assert binaries_manifest.read_bytes() == before_binaries
    assert completions_manifest.read_bytes() == before_completions


def test_ov14_binary_move_rolls_back_if_completion_manifest_commit_fails(
    tmp_path, monkeypatch
):
    dotfiles, binaries_manifest, completions_manifest = _patch_paths(
        monkeypatch, tmp_path
    )
    bin_manager.add_binary("cmd", interpreter="bash", with_completion=True)
    original_binary = dotfiles / "common" / "bin" / "cmd"
    original_completion = dotfiles / "common" / "completions" / "_cmd"

    def fail_save(*args, **kwargs):
        raise OSError("move completion failure")

    monkeypatch.setattr(completion_manager, "save_completions_manifest", fail_save)
    with pytest.raises(OSError, match="move completion failure"):
        bin_manager.move_binary("cmd", scope="host", host="laptop")

    assert original_binary.exists()
    assert original_completion.exists()
    assert not (dotfiles / "laptop" / "bin" / "cmd").exists()
    assert not (dotfiles / "laptop" / "completions" / "_cmd").exists()
    binary = _binary_entry(binaries_manifest, "cmd")
    completion = _completion_entry(completions_manifest, "cmd")
    assert binary["scope"] == "common"
    assert binary["backup"]["local"]
    assert completion["scope"] == "common"
