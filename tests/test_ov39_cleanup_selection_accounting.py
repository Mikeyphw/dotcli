from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


def text(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def load_source(rel: str, name: str):
    path = ROOT / rel
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def test_ov39_audit_coverage_exact() -> None:
    coverage = json.loads(text("tests/fixtures/ov39_audit_coverage.json"))
    expected = {"SBH-052", "SBH-090", "SBH-113", "SBH-201", "SBH-229", "SBH-230", "SBH-282", "SBH-285"}
    assert set(coverage["OV39"]) == expected
    assert len(coverage["OV39"]) == 8


def test_code_cleanup_missing_interactive_dependencies_is_failure(tmp_path: Path) -> None:
    script = ROOT / "dotfiles/common/bin/code-cleanup"
    env = os.environ.copy()
    env["PATH"] = str(tmp_path / "empty-bin")
    result = subprocess.run([sys.executable, str(script), "--clean-md"], cwd=tmp_path, env=env, text=True, capture_output=True)
    assert result.returncode == 2
    assert "Missing required interactive tool" in result.stdout


def test_legacy_clearcache_is_not_the_enabled_implementation() -> None:
    manifest = text("dotfiles/bin/binaries.yaml")
    assert "source_path: termux/tasker/clearCache.py" in manifest
    legacy = text("dotfiles/termux/bin/clearCache.py")
    assert ("refusing legacy cleanup" in legacy) or ('parent.parent / "tasker" / "clearCache.py"' in legacy)
    hardened = text("dotfiles/termux/tasker/clearCache.py")
    assert "return 1 if report.total.errors else 0" in hardened
    assert "stats.bytes_cleaned += size" in hardened


def test_check_in_use_inspection_error_is_not_safe(tmp_path: Path) -> None:
    bindir = tmp_path / "bin"
    bindir.mkdir()
    lsof = bindir / "lsof"
    lsof.write_text("#!/usr/bin/env bash\necho permission-denied >&2\nexit 1\n")
    lsof.chmod(0o755)
    target = tmp_path / "watched"
    target.mkdir()
    env = os.environ.copy()
    env["PATH"] = f"{bindir}:{env['PATH']}"
    env["TMPDIR"] = str(tmp_path / "tmp")
    (tmp_path / "tmp").mkdir()
    result = subprocess.run(["bash", str(ROOT / "dotfiles/termux/bin/check-in-use.sh"), str(target)], env=env, text=True, capture_output=True)
    assert result.returncode == 3
    assert "refusing to report the directory safe" in result.stderr


def test_check_in_use_clean_no_match_is_success(tmp_path: Path) -> None:
    bindir = tmp_path / "bin"
    bindir.mkdir()
    lsof = bindir / "lsof"
    lsof.write_text("#!/usr/bin/env bash\nexit 1\n")
    lsof.chmod(0o755)
    target = tmp_path / "watched"
    target.mkdir()
    env = os.environ.copy()
    env["PATH"] = f"{bindir}:{env['PATH']}"
    env["TMPDIR"] = str(tmp_path / "tmp")
    (tmp_path / "tmp").mkdir()
    result = subprocess.run(["bash", str(ROOT / "dotfiles/termux/bin/check-in-use.sh"), str(target)], env=env, text=True, capture_output=True)
    assert result.returncode == 0
    assert "No files are in use" in result.stdout


def test_blackbox_sweep_reports_trash_failure() -> None:
    source = text("dotfiles/common/bin/blackbox_clean_invalid")
    assert "return 1 if failures else 0" in source
    assert 'shutil.which("trash-put")' in source
    assert "No configured folder-guard paths exist" in source


def test_sims_cache_counts_only_successful_deletions(tmp_path: Path) -> None:
    base = tmp_path / "Sims3"
    base.mkdir()
    good = base / "GoodCache.package"
    bad = base / "BadCache.package"
    good.write_bytes(b"g" * 7)
    bad.write_bytes(b"b" * 11)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    rm = bindir / "rm"
    rm.write_text("#!/usr/bin/env bash\ncase \"$*\" in *BadCache.package*) exit 1;; esac\nexec /bin/rm \"$@\"\n")
    rm.chmod(0o755)
    env = os.environ.copy()
    env["PATH"] = f"{bindir}:{env['PATH']}"
    env["SIMS3_DIR"] = str(base)
    script = ROOT / "dotfiles/mike_550XDA/bin/cleanSims3Cache"
    result = subprocess.run([str(script)], env=env, text=True, capture_output=True)
    assert result.returncode == 1
    assert not good.exists()
    assert bad.exists()
    assert "Total size of successfully deleted files: 7 bytes" in result.stdout
    assert "Cleanup incomplete" in result.stderr


def test_rename_video_unknown_lsof_state_skips_for_safety() -> None:
    for rel in ["dotfiles/mike_550XDA/bin/rename_videos_with_date", "dotfiles/mike_work/bin/rename_videos_with_date"]:
        source = text(rel)
        assert "Return 0=in use, 1=not in use, 2=inspection unavailable/failed" in source
        assert "File-use state unknown, skipping for safety" in source
        assert "command -v lsof" in source


def test_delcache_near_name_directory_is_preserved(tmp_path: Path) -> None:
    home = tmp_path / "home"
    cache = home / ".cache"
    near = home / "important-cache-project"
    cache.mkdir(parents=True)
    near.mkdir(parents=True)
    (cache / "owned.bin").write_bytes(b"x" * 9)
    (near / "user.bin").write_bytes(b"y" * 9)
    env = os.environ.copy()
    env["HOME"] = str(home)
    script = ROOT / "dotfiles/mike_550XDA/bin/delCache.py"
    result = subprocess.run([sys.executable, str(script)], env=env, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    assert not (cache / "owned.bin").exists()
    assert (near / "user.bin").exists()
    assert "Total size successfully deleted: 9 bytes" in result.stdout


def test_delcache_partial_failure_counts_only_success(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    mod = load_source("dotfiles/mike_550XDA/bin/delCache.py", "ov39_delcache")
    root = tmp_path / "cache"
    root.mkdir()
    good = root / "good"
    bad = root / "bad"
    good.write_bytes(b"a" * 5)
    bad.write_bytes(b"b" * 13)
    original = Path.unlink

    def fake_unlink(self: Path, *args, **kwargs):
        if self.name == "bad":
            raise PermissionError("denied")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", fake_unlink)
    deleted, failures = mod.clear_tree_contents(root, protected=set(), dry_run=False, verbose=False)
    assert deleted == 5
    assert failures == 1
    assert not good.exists()
    assert bad.exists()
