from pathlib import Path

import pytest

from dotcli import bin_manager
from dotcli import completion_manager


def _patch_paths(monkeypatch, tmp_path):
    dotfiles = tmp_path / "dotfiles"
    (dotfiles / "common" / "bin").mkdir(parents=True)
    (dotfiles / "common" / "completions").mkdir(parents=True)
    manifest = dotfiles / "bin" / "binaries.yaml"
    completions_manifest = dotfiles / "bin" / "completions.yaml"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text("binaries: {}\n", encoding="utf-8")
    completions_manifest.write_text("completions: {}\n", encoding="utf-8")
    monkeypatch.setattr(bin_manager, "DOTFILES_DIR", dotfiles)
    monkeypatch.setattr(bin_manager, "DOTCLI_DIR", tmp_path)
    monkeypatch.setattr(bin_manager, "binaries_file", lambda: manifest)
    monkeypatch.setattr(bin_manager, "backup_dir", lambda stamp: tmp_path / "backups" / stamp)
    monkeypatch.setattr(completion_manager, "DOTFILES_DIR", dotfiles)
    monkeypatch.setattr(completion_manager, "DOTCLI_DIR", tmp_path)
    monkeypatch.setattr(completion_manager, "binaries_file", lambda: manifest)
    monkeypatch.setattr(completion_manager, "completions_file", lambda: completions_manifest)
    return dotfiles, manifest


def test_add_binary_creates_manifest_entry_and_completion_stub(tmp_path, monkeypatch):
    dotfiles, manifest = _patch_paths(monkeypatch, tmp_path)

    result = bin_manager.add_binary(
        "hello",
        scope="common",
        interpreter="python3",
        with_completion=True,
    )

    assert result["name"] == "hello"
    assert (dotfiles / "common" / "bin" / "hello").exists()
    assert (dotfiles / "common" / "completions" / "_hello").exists()
    rows = bin_manager.binary_rows()
    assert rows[0]["completion_status"] == "matched"


def test_inventory_reports_orphaned_completion(tmp_path, monkeypatch):
    dotfiles, manifest = _patch_paths(monkeypatch, tmp_path)
    orphan = dotfiles / "common" / "completions" / "_ghost"
    orphan.write_text("#compdef ghost\n", encoding="utf-8")

    rows = bin_manager.inventory_rows(kind="orphaned")

    assert rows == [
        {
            "kind": "orphaned-completion",
            "scope": "common",
            "host": "",
            "name": "_ghost",
            "path": orphan,
            "shadowing": False,
        }
    ]


def test_backup_and_restore_binary(tmp_path, monkeypatch):
    dotfiles, manifest = _patch_paths(monkeypatch, tmp_path)
    bin_manager.add_binary("restore-me", scope="common", interpreter="bash")
    target = dotfiles / "common" / "bin" / "restore-me"
    target.write_text("#!/usr/bin/env bash\necho before\n", encoding="utf-8")

    backup = bin_manager.backup_binary("restore-me")
    target.write_text("#!/usr/bin/env bash\necho after\n", encoding="utf-8")

    restored = bin_manager.restore_binary("restore-me", backup["backup_path"])

    assert restored["name"] == "restore-me"
    assert "before" in target.read_text(encoding="utf-8")


def test_sync_completion_writes_stub(tmp_path, monkeypatch):
    dotfiles, manifest = _patch_paths(monkeypatch, tmp_path)
    bin_manager.add_binary("syncme", scope="common", interpreter="bash")

    with pytest.raises(ValueError, match="replaced by `dotcli completion"):
        bin_manager.sync_completion("syncme", write_stub=True)


def test_add_completion_only_entry_appears_in_rows_and_not_orphaned(tmp_path, monkeypatch):
    dotfiles, manifest = _patch_paths(monkeypatch, tmp_path)
    completion_path = dotfiles / "common" / "completions" / "_rg"
    completion_path.write_text("#compdef rg\n", encoding="utf-8")

    result = bin_manager.add_completion_only(
        "completion__rg",
        target_name="rg",
        scope="common",
        completion_path=completion_path.relative_to(dotfiles).as_posix(),
        aliases=["ripgrep"],
    )

    assert result["name"] == "completion__rg"
    completion_row = completion_manager.show_completion("completion__rg")["row"]
    assert completion_row["target_name"] == "rg"
    assert completion_row["aliases"] == ["ripgrep"]
    assert completion_manager.completion_inventory() == []


def test_inventory_reports_ignored_non_binary_markdown(tmp_path, monkeypatch):
    dotfiles, manifest = _patch_paths(monkeypatch, tmp_path)
    note = dotfiles / "common" / "bin" / "TODO_apply_diff.md"
    note.write_text("# note\n", encoding="utf-8")

    rows = bin_manager.inventory_rows(kind="all")

    assert {
        "kind": "ignored-non-binary",
        "scope": "common",
        "host": "",
        "name": "TODO_apply_diff.md",
        "path": note,
        "shadowing": False,
    } in rows


def test_import_binary_rejects_markdown_file(tmp_path, monkeypatch):
    dotfiles, manifest = _patch_paths(monkeypatch, tmp_path)
    note = dotfiles / "common" / "bin" / "README.md"
    note.write_text("# note\n", encoding="utf-8")

    try:
        bin_manager.import_binary(note)
    except ValueError as exc:
        assert "non-binary" in str(exc)
    else:
        raise AssertionError("expected markdown import to be rejected")


def test_add_binary_tracks_language(tmp_path, monkeypatch):
    dotfiles, manifest = _patch_paths(monkeypatch, tmp_path)

    bin_manager.add_binary("hello.py", scope="common", interpreter="python3")

    row = bin_manager.show_binary("hello.py")["row"]
    assert row["language"] == "python"


def test_binary_rows_excludes_completion_only_when_requested(tmp_path, monkeypatch):
    dotfiles, manifest = _patch_paths(monkeypatch, tmp_path)
    bin_manager.add_binary("hello", scope="common", interpreter="bash")
    completion_path = dotfiles / "common" / "completions" / "_rg"
    completion_path.write_text("#compdef rg\n", encoding="utf-8")
    bin_manager.add_completion_only(
        "completion__rg",
        target_name="rg",
        scope="common",
        completion_path=completion_path.relative_to(dotfiles).as_posix(),
    )

    names = [row["name"] for row in bin_manager.binary_rows(include_completion_assets=False)]

    assert names == ["hello"]


def test_add_binary_rejects_missing_name(tmp_path, monkeypatch):
    _patch_paths(monkeypatch, tmp_path)

    with pytest.raises(ValueError, match="Binary name is required"):
        bin_manager.add_binary(None)  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="Binary name is required"):
        bin_manager.add_binary("")
