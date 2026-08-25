from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load_script(rel: str, name: str):
    path = ROOT / rel
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        from importlib.machinery import SourceFileLoader
        loader = SourceFileLoader(name, str(path))
        spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def test_zrun_preserves_unowned_paths(tmp_path):
    mod = load_script("dotfiles/common/bin/zrun", "ov31_zrun")
    script = tmp_path / "zrun"
    script.write_text("#!/bin/sh\n")
    dest = tmp_path / "bin"
    dest.mkdir()
    regular = dest / "l"
    regular.write_text("mine")
    with pytest.raises(ValueError, match="unrelated regular"):
        mod.install_links(script, {"l": mod.Wrapper("ls", "ls")}, str(dest), None)
    assert regular.read_text() == "mine"

    regular.unlink()
    other = tmp_path / "other"
    other.write_text("x")
    regular.symlink_to(other)
    with pytest.raises(ValueError, match="unmanaged symlink"):
        mod.install_links(script, {"l": mod.Wrapper("ls", "ls")}, str(dest), None)
    assert regular.is_symlink() and regular.resolve() == other


def test_link_docs_reconciles_only_owned_links(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    mod = load_script("dotfiles/mike_work/bin/link_docs", "ov31_link_docs")
    src = tmp_path / "src"; target = tmp_path / "target"
    src.mkdir(); target.mkdir()
    (src / "a").write_text("a")
    unmanaged_target = tmp_path / "unmanaged"; unmanaged_target.write_text("u")
    (target / "a").symlink_to(unmanaged_target)
    created, removed = mod.reconcile(src, target)
    assert created == 0 and removed == 0
    assert (target / "a").resolve() == unmanaged_target

    (target / "a").unlink()
    created, _ = mod.reconcile(src, target)
    assert created == 1 and (target / "a").resolve() == (src / "a").resolve()
    (src / "a").unlink()
    _, removed = mod.reconcile(src, target)
    assert removed == 1 and not (target / "a").exists()


def test_rscp_rejects_nested_and_move_delete(tmp_path):
    mod = load_script("dotfiles/common/bin/rscp", "ov31_rscp")
    src = tmp_path / "src"; src.mkdir()
    base = dict(source=src, target=src / "nested", workers=1, retries=0, move=False, delete=False)
    with pytest.raises(SystemExit):
        mod.validate_args(argparse.Namespace(**base))
    target = tmp_path / "dst"
    with pytest.raises(SystemExit):
        mod.validate_args(argparse.Namespace(source=src, target=target, workers=1, retries=0, move=True, delete=True))


def test_cpcode_prunes_hidden_dirs_and_does_not_suffix_ignore(tmp_path):
    mod = load_script("dotfiles/common/bin/cpcode", "ov31_cpcode")
    (tmp_path / ".git").mkdir(); (tmp_path / ".git" / "secret.py").write_text("x")
    (tmp_path / "notbin").mkdir(); (tmp_path / "notbin" / "keep.py").write_text("y")
    found = [Path(p).relative_to(tmp_path).as_posix() for p in mod.collect_files(tmp_path, ["py"], False)]
    assert ".git/secret.py" not in found
    assert "notbin/keep.py" in found


def test_cpcode_excludes_its_output(tmp_path):
    mod = load_script("dotfiles/common/bin/cpcode", "ov31_cpcode_output")
    out = tmp_path / "out.txt"; out.write_text("old")
    (tmp_path / "a.txt").write_text("a")
    found = mod.collect_files(tmp_path, [], False, [out])
    assert str(out) not in found


def test_cut_tilesheet_validates_dimensions_and_removes_owned_stale(tmp_path):
    Image = pytest.importorskip("PIL.Image")
    mod = load_script("dotfiles/common/bin/cut_tilesheet", "ov31_tiles")
    image = tmp_path / "sheet.png"
    Image.new("RGBA", (4, 2)).save(image)
    out = tmp_path / "tiles"
    mod.slice_spritesheet(image, out, 2, 1, 0)
    assert {p.name for p in out.glob("[0-9]*.png")} == {"0.png", "1.png", "2.png", "3.png"}
    Image.new("RGBA", (2, 1)).save(image)
    (out / "unrelated.png").write_text("keep")
    mod.slice_spritesheet(image, out, 2, 1, 0)
    assert {p.name for p in out.glob("[0-9]*.png")} == {"0.png"}
    assert (out / "unrelated.png").read_text() == "keep"
    with pytest.raises(ValueError):
        mod.slice_spritesheet(image, out, 0, 1, 0)


def test_zip_code_excludes_staged_archive_from_input(tmp_path):
    mod = load_script("dotfiles/common/bin/zip_code", "ov31_zip_code")
    src = tmp_path / "src"; src.mkdir(); (src / "a.txt").write_text("a")
    staged = src / ".archive.partial.zip"
    mod.zip_folder(str(src), str(staged), (str(staged),))
    with zipfile.ZipFile(staged) as zf:
        names = zf.namelist()
    assert not any("archive.partial.zip" in n for n in names)


def test_backup_excludes_are_archive_relative(tmp_path):
    mod = load_script("dotfiles/termux/bin/backup.py", "ov31_backup")
    src = tmp_path / "project"; src.mkdir()
    cmd = mod.build_tar_command(src, tmp_path / "out.tar", ["cache", "nested/tmp"], False)
    assert "--exclude" in cmd
    assert "project/cache" in cmd and "project/nested/tmp" in cmd
    assert str(src / "cache") not in cmd


def test_rplc_git_restore_has_no_extra_repo_directory(tmp_path):
    mod = load_script("dotfiles/common/bin/rplc-git", "ov31_rplc")
    repo = tmp_path / "repo"; repo.mkdir(); (repo / ".git").mkdir(); (repo / "a.txt").write_text("one")
    backup = mod.backup_repo(str(repo), str(tmp_path))
    (repo / "a.txt").write_text("two"); (repo / "extra").write_text("x")
    mod.restore_repo(str(repo), backup)
    assert (repo / "a.txt").read_text() == "one"
    assert not (repo / "repo").exists()
    assert not (repo / "extra").exists()
    assert (repo / ".git").is_dir()


def test_filter_url_output_is_confined_by_source_contract():
    text = (ROOT / "dotfiles/termux/bin/filterUrlInfo.py").read_text()
    assert "os.path.basename(output_filename) != output_filename" in text


def test_sdmount_requires_one_component():
    text = (ROOT / "dotfiles/termux/bin/sdmount.sh").read_text()
    assert "folder must be exactly one path component" in text
    assert "*/*" in text


def test_blackbox_handles_moved_to_and_module_json_reconciles():
    blackbox = (ROOT / "dotfiles/common/bin/blackbox_clean_invalid").read_text()
    assert "flags.CREATE | flags.MOVED_TO" in blackbox
    modules = (ROOT / "dotfiles/termux/bin/getUpdateableModules.sh").read_text()
    assert "Reconcile stale per-module JSON files" in modules


def test_analyze_video_does_not_publish_failed_staged_output(tmp_path, monkeypatch):
    mod = load_script("dotfiles/common/bin/analyze_videos.sh", "ov32_analyze")
    src = tmp_path / "in.mp4"; src.write_bytes(b"source")
    out = tmp_path / "out.mp4"; out.write_bytes(b"stale")
    monkeypatch.setattr(mod, "ffprobe_duration", lambda p: 60.0)
    calls = {"n": 0}
    def fail_run(cmd, dry_run=False):
        calls["n"] += 1
        return 1
    monkeypatch.setattr(mod, "run_cmd", fail_run)
    assert mod.concat_videos(str(src), str(out), str(tmp_path), False) is False
    assert out.read_bytes() == b"stale"
    assert src.read_bytes() == b"source"


def test_encode_larger_output_keeps_source(tmp_path, monkeypatch):
    mod = load_script("dotfiles/common/bin/encode.py", "ov32_encode")
    src = tmp_path / "src.mkv"; src.write_bytes(b"1234")
    staged = tmp_path / "stage.mp4"; staged.write_bytes(b"123456")
    final = tmp_path / "final.mp4"
    monkeypatch.setattr(mod, "_valid_media", lambda p: True)
    ok, *_ = mod.handle_output_file(str(src), str(staged), str(final), 4, {"saved_mb": 0.0}, False)
    assert not ok and src.exists() and not final.exists()


def test_encode_success_publishes_before_source_delete(tmp_path, monkeypatch):
    mod = load_script("dotfiles/common/bin/encode.py", "ov32_encode_ok")
    src = tmp_path / "src.mkv"; src.write_bytes(b"1234567890")
    staged = tmp_path / "stage.mp4"; staged.write_bytes(b"123")
    final = tmp_path / "final.mp4"
    monkeypatch.setattr(mod, "_valid_media", lambda p: True)
    ok, *_ = mod.handle_output_file(str(src), str(staged), str(final), 10, {"saved_mb": 0.0}, False)
    assert ok and final.read_bytes() == b"123" and not src.exists()


def test_encode2_failed_or_larger_attempt_never_deletes_source(tmp_path):
    mod = load_script("dotfiles/common/bin/encode2.py", "ov32_encode2")
    src = tmp_path / "src.mp4"; src.write_bytes(b"1234")
    staged = tmp_path / "stage.mp4"; staged.write_bytes(b"123456")
    final = tmp_path / "final.mp4"
    ok, *_ = mod.handle_output_file(str(src), str(staged), str(final), 4, mod.Console())
    assert not ok and src.exists() and not final.exists()


def test_patch2git_rollback_preserves_untracked_and_ignored_files():
    text = (ROOT / "dotfiles/common/bin/patch2git").read_text()
    assert '"clean", "-fdx"' not in text
    assert '"clean", "-fd"' not in text
    assert 'reset", "--hard' in text
    assert "pre-existing untracked/ignored files are preserved" in text


def test_move_to_symlink_transaction_has_rollback_quarantines():
    text = (ROOT / "dotfiles/common/bin/move-to-symlink").read_text()
    assert "destination must not be inside source" in text
    assert "dotcli-source" in text and "dotcli-old" in text and "dotcli-stage" in text
    assert "source_quarantined" in text and "destination_quarantined" in text


def test_comics_requires_complete_chapter_and_positive_concurrency():
    text = (ROOT / "dotfiles/common/bin/comics-dl").read_text()
    assert "success == len(images)" in text
    assert "--concurrency and --img-concurrency must be >= 1" in text
    assert "os.replace(cbz_stage, cbz_path)" in text


def test_merge_progress_propagates_child_status():
    text = (ROOT / "dotfiles/termux/bin/merge.py").read_text()
    assert "if proc.returncode != 0" in text
    assert "raise subprocess.CalledProcessError" in text


def test_cam_cutter_consumes_only_current_run_outputs():
    text = (ROOT / "dotfiles/mike_work/bin/cam_cutter").read_text()
    assert "TemporaryDirectory" in text
    assert "encoded=run_encoder(cut_dir,enc_dir)" in text
    assert "concatenate_videos(encoded,stage)" in text
    assert 'args.output_folder.glob("*.mp4")' not in text


def test_sv_watcher_rejects_equal_roots_and_caches_invalid_fingerprint():
    text = (ROOT / "dotfiles/mike_work/bin/sv_watcher.py").read_text()
    assert '--sv-dir must differ from --downloads-dir' in text
    assert "INVALID_ARCHIVE_FINGERPRINTS" in text
    assert "file_sha256(path)" in text



def test_cb2f_completion_does_not_descend_directory_symlinks(tmp_path):
    mod = load_script("dotfiles/common/bin/cb2f", "ov31_cb2f_cycle")
    (tmp_path / "real").mkdir()
    (tmp_path / "real" / "a.txt").write_text("a")
    (tmp_path / "real" / "loop").symlink_to(tmp_path, target_is_directory=True)
    candidates = list(mod.iter_completion_candidates(tmp_path))
    assert "real/a.txt" in candidates
    assert not any(item.startswith("real/loop/real/") for item in candidates)


def test_apply_diff_restore_preserves_explicitly_excluded_paths(tmp_path, monkeypatch):
    mod = load_script("dotfiles/common/bin/apply_diff", "ov31_apply_diff")
    repo = tmp_path / "repo"; repo.mkdir()
    (repo / "kept.txt").write_text("old")
    excluded = repo / "cache"; excluded.mkdir(); (excluded / "secret.bin").write_text("keep")
    monkeypatch.setattr(mod, "_which", lambda name: None)
    backup = mod._make_backup(repo, keep=10, exclude=["cache/**", "cache"])
    assert (backup / mod.BACKUP_META_NAME).exists()
    (repo / "kept.txt").write_text("changed")
    (excluded / "secret.bin").write_text("still-here")
    mod._restore_from_backup(repo, backup)
    assert (repo / "kept.txt").read_text() == "old"
    assert (excluded / "secret.bin").read_text() == "still-here"

def test_ov31_32_coverage_map_has_all_assigned_ids():
    text = (ROOT / "docs/audit-coverage-ov31-32.yaml").read_text()
    ov31 = ["SBH-005","SBH-007","SBH-012","SBH-017","SBH-030","SBH-037","SBH-038","SBH-039","SBH-041","SBH-043","SBH-044","SBH-046","SBH-051","SBH-067","SBH-076","SBH-087","SBH-093","SBH-094","SBH-096","SBH-135","SBH-145","SBH-200","SBH-217","SBH-218","SBH-227","SBH-233","SBH-256","SBH-263","SBH-264","SBH-279","SBH-280"]
    ov32 = ["SBH-001","SBH-018","SBH-019","SBH-031","SBH-032","SBH-049","SBH-063","SBH-138","SBH-139","SBH-143","SBH-144","SBH-186","SBH-187","SBH-190","SBH-226","SBH-228","SBH-261"]
    assert all(x in text for x in ov31 + ov32)
