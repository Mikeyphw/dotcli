from pathlib import Path

from dotcli import bin_manager


def _patch_paths(monkeypatch, tmp_path):
    dotfiles = tmp_path / "dotfiles"
    (dotfiles / "common" / "bin").mkdir(parents=True)
    (dotfiles / "common" / "completions").mkdir(parents=True)
    manifest = dotfiles / "bin" / "binaries.yaml"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text("binaries: {}\n", encoding="utf-8")
    monkeypatch.setattr(bin_manager, "DOTFILES_DIR", dotfiles)
    monkeypatch.setattr(bin_manager, "DOTCLI_DIR", tmp_path)
    monkeypatch.setattr(bin_manager, "binaries_file", lambda: manifest)
    monkeypatch.setattr(bin_manager, "backup_dir", lambda stamp: tmp_path / "backups" / stamp)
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

    result = bin_manager.sync_completion("syncme", write_stub=True)

    completion_path = dotfiles / "common" / "completions" / "_syncme"
    assert result["path"] == completion_path
    assert completion_path.exists()
    assert "#compdef syncme" in completion_path.read_text(encoding="utf-8")

