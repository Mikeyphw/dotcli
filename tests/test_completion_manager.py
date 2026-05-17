from pathlib import Path

from dotcli import completion_manager


def _patch_paths(monkeypatch, tmp_path):
    dotfiles = tmp_path / "dotfiles"
    (dotfiles / "common" / "completions").mkdir(parents=True)
    (dotfiles / "bin").mkdir(parents=True)
    completions_manifest = dotfiles / "bin" / "completions.yaml"
    binaries_manifest = dotfiles / "bin" / "binaries.yaml"
    completions_manifest.write_text("completions: {}\n", encoding="utf-8")
    binaries_manifest.write_text("binaries: {}\n", encoding="utf-8")
    monkeypatch.setattr(completion_manager, "DOTFILES_DIR", dotfiles)
    monkeypatch.setattr(completion_manager, "DOTCLI_DIR", tmp_path)
    monkeypatch.setattr(completion_manager, "completions_file", lambda: completions_manifest)
    monkeypatch.setattr(completion_manager, "binaries_file", lambda: binaries_manifest)
    return dotfiles


def test_add_completion_creates_stub(tmp_path, monkeypatch):
    dotfiles = _patch_paths(monkeypatch, tmp_path)

    result = completion_manager.add_completion("hello_completion", target_name="hello", scope="common")

    assert result["name"] == "hello_completion"
    assert (dotfiles / "common" / "completions" / "_hello").exists()


def test_generate_completion_uses_generated_by(tmp_path, monkeypatch):
    _patch_paths(monkeypatch, tmp_path)
    completion_manager.add_completion(
        "generated_completion",
        target_name="hello",
        scope="common",
        kind="generated",
        generated_by="printf '#compdef hello\\n'",
    )

    result = completion_manager.generate_completion("generated_completion")

    assert "#compdef hello" in result["path"].read_text(encoding="utf-8")
