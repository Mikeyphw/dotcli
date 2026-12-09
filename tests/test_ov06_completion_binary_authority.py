from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from dotcli import bin_manager, completion_manager
from dotcli.completion_renderers import registered_renderer_ids, render_completion

REPO_ROOT = Path(__file__).resolve().parents[1]
DOTFILES = REPO_ROOT / "dotfiles"


def _load_yaml(relative: str) -> dict:
    return yaml.safe_load((DOTFILES / relative).read_text(encoding="utf-8"))


def test_ov06_special_completion_assets_are_renderer_backed_and_semantic() -> None:
    completions = _load_yaml("bin/completions.yaml")["completions"]
    expected = {
        "rc-grab.py": ("dotcli_ov06_rc_grab_v1", "sed 's/:$//'"),
        "startubuntu.zsh": ("dotcli_ov06_startubuntu_v1", "command argument"),
        "cb2f": ("dotcli_ov06_cb2f_v1", "${commands[cb2f]:-cb2f}"),
        "rscp": ("dotcli_ov06_rscp_v1", "#compdef rscp rsy"),
    }
    for name, (renderer_id, needle) in expected.items():
        entry = completions[name]
        assert entry["generated_by"] == renderer_id
        assert renderer_id in registered_renderer_ids()
        rendered = render_completion(name, entry)
        assert needle in rendered
        assert (DOTFILES / entry["source_path"]).read_text(encoding="utf-8") == rendered


def test_ov06_generate_completion_uses_registry_not_shell(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    called = False

    def forbidden(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("registry renderer should not spawn generated_by as shell")

    monkeypatch.setattr(completion_manager, "run_cancellable", forbidden)
    result = completion_manager.generate_completion("cb2f")
    assert result["renderer"] == "dotcli_ov06_cb2f_v1"
    assert called is False
    assert "${commands[cb2f]:-cb2f}" in result["path"].read_text(encoding="utf-8")


def test_ov06_completion_doctor_detects_stale_generated_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dotfiles = tmp_path / "dotfiles"
    completion_path = dotfiles / "common" / "completions" / "_cb2f"
    manifest_path = dotfiles / "bin" / "completions.yaml"
    binary_manifest_path = dotfiles / "bin" / "binaries.yaml"
    completion_path.parent.mkdir(parents=True)
    manifest_path.parent.mkdir(parents=True)
    completion_path.write_text("#compdef cb2f\n# stale\n", encoding="utf-8")
    manifest_path.write_text(
        """
completions:
  cb2f:
    enabled: true
    scope: common
    target_name: cb2f
    source_path: common/completions/_cb2f
    kind: zsh
    generated_by: dotcli_ov06_cb2f_v1
    binary: cb2f
""".strip() + "\n",
        encoding="utf-8",
    )
    binary_manifest_path.write_text("binaries: {}\n", encoding="utf-8")
    monkeypatch.setattr(completion_manager, "DOTFILES_DIR", dotfiles)
    monkeypatch.setattr(completion_manager, "DOTCLI_DIR", tmp_path)
    monkeypatch.setattr(completion_manager, "completions_file", lambda: manifest_path)
    monkeypatch.setattr(
        completion_manager, "binaries_file", lambda: binary_manifest_path
    )
    completion_manager._invalidate_completion_caches()

    issues = completion_manager.completion_doctor("cb2f")
    assert "generated completion file is stale" in issues[0]["problems"]


def test_ov06_binary_doctor_does_not_run_git_status_per_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden_git_status(paths):
        raise AssertionError(
            "binary_doctor should not enrich git status while validating"
        )

    monkeypatch.setattr(bin_manager, "_git_status_for_paths", forbidden_git_status)
    issues = bin_manager.binary_doctor("cb2f")
    assert issues and issues[0]["name"] == "cb2f"


def test_ov06_binary_doctor_flags_missing_script_shebang(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dotfiles = tmp_path / "dotfiles"
    script = dotfiles / "common" / "bin" / "tool"
    manifest = dotfiles / "bin" / "binaries.yaml"
    completions = dotfiles / "bin" / "completions.yaml"
    script.parent.mkdir(parents=True)
    manifest.parent.mkdir(parents=True)
    script.write_text("echo nope\n", encoding="utf-8")
    script.chmod(0o755)
    manifest.write_text(
        """
binaries:
  tool:
    enabled: true
    scope: common
    source_path: common/bin/tool
    target_name: tool
    kind: script
    asset_kind: binary
""".strip() + "\n",
        encoding="utf-8",
    )
    completions.write_text("completions: {}\n", encoding="utf-8")
    monkeypatch.setattr(bin_manager, "DOTFILES_DIR", dotfiles)
    monkeypatch.setattr(bin_manager, "DOTCLI_DIR", tmp_path)
    monkeypatch.setattr(bin_manager, "binaries_file", lambda: manifest)
    monkeypatch.setattr(bin_manager.completions, "DOTFILES_DIR", dotfiles)
    monkeypatch.setattr(bin_manager.completions, "DOTCLI_DIR", tmp_path)
    monkeypatch.setattr(bin_manager.completions, "binaries_file", lambda: manifest)
    monkeypatch.setattr(
        bin_manager.completions, "completions_file", lambda: completions
    )
    completion_manager._invalidate_completion_caches()

    issues = bin_manager.binary_doctor("tool")
    assert "script entry is missing first-line shebang" in issues[0]["problems"]
