from __future__ import annotations

import os
import subprocess
import tarfile
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "dotfiles" / "common" / "bin" / "pack_repo"
TEST_PATH = os.environ.get("PATH", os.defpath)


def _run_git(repo_dir: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo_dir, check=True, text=True, capture_output=True)


def _init_git_repo(repo_dir: Path) -> None:
    _run_git(repo_dir, "init")
    _run_git(repo_dir, "config", "user.email", "test@example.com")
    _run_git(repo_dir, "config", "user.name", "Test User")


def _create_mixed_repo(repo_dir: Path) -> None:
    _init_git_repo(repo_dir)
    (repo_dir / ".gitignore").write_text(
        "\n".join(["bin/", "obj/", "build/", "__pycache__/", "*.pyc"]) + "\n",
        encoding="utf-8",
    )
    (repo_dir / "README.md").write_text("readme\n", encoding="utf-8")
    (repo_dir / "src").mkdir()
    (repo_dir / "src" / "main.py").write_text("print('hello')\n", encoding="utf-8")
    (repo_dir / "src" / "module.py").write_text("value = 1\n", encoding="utf-8")
    (repo_dir / "app").mkdir()
    (repo_dir / "app" / "Program.cs").write_text("class Program {}\n", encoding="utf-8")
    (repo_dir / "app" / "bin" / "Debug").mkdir(parents=True)
    (repo_dir / "app" / "bin" / "Debug" / "ignored.dll").write_text("x", encoding="utf-8")
    (repo_dir / "obj" / "Debug").mkdir(parents=True)
    (repo_dir / "obj" / "Debug" / "ignored.tmp").write_text("x", encoding="utf-8")
    (repo_dir / "build").mkdir()
    (repo_dir / "build" / "ignored.txt").write_text("x", encoding="utf-8")
    (repo_dir / "__pycache__").mkdir()
    (repo_dir / "__pycache__" / "ignored.pyc").write_text("x", encoding="utf-8")
    _run_git(repo_dir, "add", ".gitignore", "README.md", "src/main.py", "app/Program.cs")
    _run_git(repo_dir, "commit", "-m", "initial")


def _archive_members(archive_path: Path) -> set[str]:
    with tarfile.open(archive_path, "r:gz") as tar:
        return set(tar.getnames())


def test_pack_repo_creates_timestamped_archive_and_cleans_previous_ones(tmp_path, monkeypatch):
    repo_dir = tmp_path / "mixed-repo"
    output_home = tmp_path / "home"
    output_dir = output_home / "Downloads" / "repos"
    repo_dir.mkdir()
    output_dir.mkdir(parents=True)
    _create_mixed_repo(repo_dir)

    (output_dir / "mixed-repo-20240101-010101.tar.gz").write_text("old1", encoding="utf-8")
    (output_dir / "mixed-repo-20240102-010101.tar.gz").write_text("old2", encoding="utf-8")
    (output_dir / "unrelated-20240101-010101.tar.gz").write_text("keep", encoding="utf-8")

    result = subprocess.run(
        [str(SCRIPT), str(repo_dir)],
        cwd=REPO_ROOT,
        env={"HOME": str(output_home), "PATH": TEST_PATH},
        text=True,
        capture_output=True,
        check=True,
    )

    created = sorted(output_dir.glob("mixed-repo-*.tar.gz"))
    assert len(created) == 1
    assert created[0].name in result.stdout
    assert not (output_dir / "mixed-repo-20240101-010101.tar.gz").exists()
    assert not (output_dir / "mixed-repo-20240102-010101.tar.gz").exists()
    assert (output_dir / "unrelated-20240101-010101.tar.gz").exists()

    members = _archive_members(created[0])
    assert "README.md" in members
    assert "src/main.py" in members
    assert "src/module.py" in members
    assert "app/Program.cs" in members
    assert "app/bin/Debug/ignored.dll" not in members
    assert "obj/Debug/ignored.tmp" not in members
    assert "build/ignored.txt" not in members
    assert "__pycache__/ignored.pyc" not in members
    assert all(not name.startswith(".git/") for name in members)


def test_pack_repo_can_include_git_metadata(tmp_path):
    repo_dir = tmp_path / "repo"
    output_dir = tmp_path / "archives"
    repo_dir.mkdir()
    _init_git_repo(repo_dir)
    (repo_dir / "file.txt").write_text("content\n", encoding="utf-8")
    _run_git(repo_dir, "add", "file.txt")
    _run_git(repo_dir, "commit", "-m", "add file")

    subprocess.run(
        [str(SCRIPT), "--include-git", "--output-dir", str(output_dir), str(repo_dir)],
        cwd=REPO_ROOT,
        env={"HOME": str(tmp_path / "home"), "PATH": TEST_PATH},
        text=True,
        capture_output=True,
        check=True,
    )

    archive = next(output_dir.glob("repo-*.tar.gz"))
    members = _archive_members(archive)
    assert "file.txt" in members
    assert any(name.startswith(".git/") for name in members)
    assert ".git/HEAD" in members


def test_pack_repo_is_registered_as_common_binary():
    binaries_text = (REPO_ROOT / "dotfiles" / "bin" / "binaries.yaml").read_text(encoding="utf-8")
    functions_text = (REPO_ROOT / "dotfiles" / "bin" / "functions.yaml").read_text(encoding="utf-8")

    assert "pack_repo:" in binaries_text
    assert "source_path: common/bin/pack_repo" in binaries_text
    assert "pack_repo:" not in functions_text


def test_common_bin_scripts_are_registered():
    binaries_text = (REPO_ROOT / "dotfiles" / "bin" / "binaries.yaml").read_text(encoding="utf-8")

    for name in ("rscp", "repo-clean", "move-to-symlink"):
        assert f"{name}:" in binaries_text
        assert f"source_path: common/bin/{name}" in binaries_text


def test_common_completion_scripts_are_registered():
    completions_text = (REPO_ROOT / "dotfiles" / "bin" / "completions.yaml").read_text(encoding="utf-8")
    completions_dir = REPO_ROOT / "dotfiles" / "common" / "completions"

    expectations = {
        "pack_repo": "#compdef pack_repo",
        "repo-clean": "#compdef repo-clean",
        "rscp": "#compdef rscp rsy",
        "move-to-symlink": "#compdef move-to-symlink",
    }

    for name, header in expectations.items():
        assert f"{name}:" in completions_text
        assert f"source_path: common/completions/_{name}" in completions_text
        assert header in (completions_dir / f"_{name}").read_text(encoding="utf-8")
