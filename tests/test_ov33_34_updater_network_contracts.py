from __future__ import annotations

import importlib.util
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOT = ROOT / "dotfiles"


def text(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def make_exe(path: Path, body: str) -> None:
    path.write_text("#!/usr/bin/env bash\nset -e\n" + body, encoding="utf-8")
    path.chmod(0o755)


def run_script(path: Path, *args: str, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    first = path.read_text(encoding="utf-8", errors="ignore").splitlines()[0] if path.exists() else ""
    if "bash" in first or "zsh" in first:
        argv = ["bash", str(path), *args]
    else:
        argv = [str(path), *args]
    return subprocess.run(argv, env=env, text=True, capture_output=True, timeout=15)


def test_ov33_theme_archive_is_zip_and_validated_before_publish():
    source = text("dotfiles/common/bin/omp-set-theme")
    assert "unzip -tq" in source
    assert "unzip -jq" in source
    assert "gunzip -c" not in source
    assert "curl --fail" in source


def test_ov33_yt_dlp_failed_download_preserves_live_binary(tmp_path: Path):
    bindir = tmp_path / "bin"; bindir.mkdir()
    target = tmp_path / "target" / "yt-dlp"; target.parent.mkdir()
    make_exe(target, "echo 2024.01.01\n")
    curl = bindir / "curl"
    make_exe(curl, r'''
for arg in "$@"; do
  case "$arg" in
    *api.github.com*) printf '%s\n' '{"tag_name":"2026.08.25"}'; exit 0;;
    *releases/latest/download*) exit 22;;
  esac
done
exit 22
''')
    env = os.environ.copy(); env.update(PATH=f"{bindir}:{env['PATH']}", YT_DLP_TARGET=str(target), HOME=str(tmp_path))
    result = run_script(DOT / "termux/bin/yt-dlp_updater", env=env)
    assert result.returncode != 0
    assert target.read_text().endswith("echo 2024.01.01\n")
    assert not list(target.parent.glob(".yt-dlp.*"))


def test_ov33_yt_dlp_validated_stage_replaces_target(tmp_path: Path):
    bindir = tmp_path / "bin"; bindir.mkdir()
    target = tmp_path / "target" / "yt-dlp"; target.parent.mkdir()
    make_exe(target, "echo 2024.01.01\n")
    curl = bindir / "curl"
    make_exe(curl, r'''
out=""
prev=""
for arg in "$@"; do
  if [ "$prev" = "-o" ]; then out="$arg"; fi
  prev="$arg"
done
case " $* " in
  *api.github.com*) printf '%s\n' '{"tag_name":"2026.08.25"}';;
  *releases/latest/download*) cat >"$out" <<'EOF'
#!/usr/bin/env bash
echo 2026.08.25
EOF
  ;;
  *) exit 22;;
esac
''')
    env = os.environ.copy(); env.update(PATH=f"{bindir}:{env['PATH']}", YT_DLP_TARGET=str(target), HOME=str(tmp_path))
    result = run_script(DOT / "termux/bin/yt-dlp_updater", env=env)
    assert result.returncode == 0, result.stderr
    assert "2026.08.25" in subprocess.check_output([str(target)], text=True)


def test_ov33_rclone_build_failure_preserves_old_install_and_sources(tmp_path: Path):
    bindir = tmp_path / "bin"; bindir.mkdir()
    home = tmp_path / "home"; home.mkdir()
    (home / "rclone").mkdir(); (home / "rclone/old").write_text("keep")
    (home / "go").mkdir(); (home / "go/old").write_text("keep")
    target = home / ".local/bin/rclone"; target.parent.mkdir(parents=True)
    make_exe(target, "echo old-rclone\n")
    make_exe(bindir / "git", 'dest="${@: -1}"; mkdir -p "$dest"; exit 0\n')
    make_exe(bindir / "make", 'exit 2\n')
    env = os.environ.copy(); env.update(PATH=f"{bindir}:{env['PATH']}", HOME=str(home), TMPDIR=str(tmp_path))
    result = run_script(DOT / "termux/bin/rcloneGitUpdate.sh", env=env)
    assert result.returncode != 0
    assert (home / "rclone/old").read_text() == "keep"
    assert (home / "go/old").read_text() == "keep"
    assert "old-rclone" in subprocess.check_output([str(target)], text=True)


def test_ov33_download_scrcpy_invalid_api_does_not_touch_live_install(tmp_path: Path):
    bindir = tmp_path / "bin"; bindir.mkdir()
    live = tmp_path / "scrcpy"; live.mkdir(); (live / "sentinel").write_text("old")
    curl = bindir / "curl"
    make_exe(curl, r'''
out=""; prev=""
for arg in "$@"; do [ "$prev" = "-o" ] && out="$arg"; prev="$arg"; done
printf '%s\n' '{"assets":[{"name":"scrcpy-linux-x86_64.tar.gz","browser_download_url":null}]}' >"$out"
''')
    env = os.environ.copy(); env.update(PATH=f"{bindir}:{env['PATH']}", SCRCPY_INSTALL_DIR=str(live), HOME=str(tmp_path))
    result = run_script(DOT / "mike_550XDA/bin/download_scrcpy", env=env)
    assert result.returncode != 0
    assert (live / "sentinel").read_text() == "old"


def load_scrcpyw(path: Path):
    from importlib.machinery import SourceFileLoader
    loader = SourceFileLoader("scrcpyw_ov33", str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec and spec.loader
    import sys
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    spec.loader.exec_module(module)
    return module


def test_ov33_scrcpyw_state_failure_rolls_back_partial_version_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    mod = load_scrcpyw(DOT / "mike_550XDA/bin/scrcpyw")
    install_root = tmp_path / "versions"; install_root.mkdir()
    version_dir = install_root / "3.3"; version_dir.mkdir(); (version_dir / "partial").write_text("old")
    release = {"tag_name": "v3.3", "assets": [{"name": "scrcpy-linux-x86_64.tar.gz", "browser_download_url": "https://example.invalid/a.tar.gz"}], "html_url": "https://example.invalid/release"}
    monkeypatch.setattr(mod, "cached_latest_release", lambda config, force=False: release)
    monkeypatch.setattr(mod, "select_release_asset", lambda rel: rel["assets"][0])
    monkeypatch.setattr(mod, "download_to", lambda url, dest: dest.write_bytes(b"archive"))
    def extract(_archive, dest):
        binary = dest / "scrcpy"; binary.write_text("binary"); binary.chmod(0o755)
    monkeypatch.setattr(mod, "extract_archive", extract)
    monkeypatch.setattr(mod.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0))
    class Store:
        def load_state(self): return {"installed_version": "old", "binary_path": "/old"}
        def save_state(self, state): raise OSError("late state failure")
    monkeypatch.setattr(mod, "store", Store())
    monkeypatch.setattr(mod, "ui", SimpleNamespace(info=lambda *a, **k: None))
    with pytest.raises(OSError, match="late state failure"):
        mod.install_latest_release({"install_dir": str(install_root)}, force_refresh=True)
    assert (version_dir / "partial").read_text() == "old"
    assert not (version_dir / "scrcpy").exists()
    assert not list(install_root.glob(".3.3.previous-*"))


def test_ov33_chroot_rootfs_uses_partial_validation_and_staged_extract():
    source = text("dotfiles/chroot-setup/setup.py")
    assert "mkstemp" in source and ".part" in source
    assert "[\"tar\", \"-tzf\"" in source
    assert "valid_rootfs" in source
    assert "bin/sh" in source
    assert "mkdtemp" in source and ".extract-" in source
    assert "os.replace(stage, chroot_dir)" in source
    assert "rootfs-corrupt-" in source
    assert "valid_archive" in source


def test_ov34_chroot_send_topology_uses_mobile_8022_and_pc_22(tmp_path: Path):
    bindir = tmp_path / "bin"; bindir.mkdir(); capture = tmp_path / "argv"
    make_exe(bindir / "rsync", f'printf "%s\\n" "$@" > {capture!s}; exit 0\n')
    env = os.environ.copy(); env.update(PATH=f"{bindir}:{env['PATH']}", HOME=str(tmp_path), PREFIX="/usr")
    result = run_script(DOT / "common/bin/chroot-send", "--timeout", "5", env=env)
    assert result.returncode == 0, result.stderr
    argv = capture.read_text()
    assert "-p 8022" in argv
    assert "u0_a425@192.168.15.20:/data/local/tmp/chrootubuntu" in argv
    result = run_script(DOT / "common/bin/chroot-send", "--source", "mobile", "--timeout", "5", env=env)
    assert result.returncode == 0
    argv = capture.read_text()
    assert "-p 8022" in argv
    assert "u0_a425@192.168.15.20:/data/local/tmp/chrootubuntu/" in argv
    assert "/media/mike/HomeII/chrootubuntu/chrootubuntu" in argv


def test_ov34_send_command_has_bounded_default_and_unique_remote_result():
    source = text("dotfiles/common/bin/send_command")
    assert 'MAX_WAIT=30' in source
    assert 'ConnectTimeout=8' in source
    assert 'timeout 8 adb connect' in source
    assert 'nonce="$$-$RANDOM"' in source
    assert 'MAX_WAIT=6900' not in source


def test_ov34_count_accepts_remote_root_and_queries_once(tmp_path: Path):
    bindir = tmp_path / "bin"; bindir.mkdir(); calls = tmp_path / "calls"
    make_exe(bindir / "rclone", f'echo x >> {calls!s}; printf "a.mp4\\nb.mp4\\n"\n')
    env = os.environ.copy(); env.update(PATH=f"{bindir}:{env['PATH']}", RCLONE_BIN=str(bindir / "rclone"))
    result = run_script(DOT / "common/bin/count", "remote:", "*.mp4", "--verbose", env=env)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines()[-1] == "2"
    assert calls.read_text().splitlines() == ["x"]


def test_ov34_rclone_mount_performs_real_remote_validation():
    source = text("dotfiles/termux/bin/rclone_mount.sh")
    block = source.split("check_remote_exists() {", 1)[1].split("}\n", 1)[0]
    assert "return 0" not in block
    assert "listremotes" in block
    assert "lsd" in block
    assert "timeout 10" in block and "timeout 20" in block


def test_ov34_merge_remote_detection_requires_configured_rclone_remote():
    source = text("dotfiles/termux/bin/merge.py")
    assert 'REMOTE_IS_RCLONE' in source
    assert '["rclone", "listremotes"]' in source
    assert 'return ":" in path' not in source
    assert 'timeout=10' in source


def test_ov34_webdav_service_name_sanitizes_slashes_and_validates_port():
    for host in ("mike_550XDA", "mike_work"):
        source = text(f"dotfiles/{host}/bin/rclone-webdav-servers.sh")
        assert "tr -c 'A-Za-z0-9_.-' '-'" in source
        assert ("PORT >= 1 && PORT <= 65535" in source) or ("PORT < 1 || PORT > 65535" in source)



def test_ov34_chroot_send_mobile_host_uses_pc_port_22(tmp_path: Path):
    bindir = tmp_path / "bin"; bindir.mkdir(); capture = tmp_path / "argv-mobile"
    make_exe(bindir / "rsync", f'printf "%s\\n" "$@" > {capture!s}; exit 0\n')
    env = os.environ.copy(); env.update(PATH=f"{bindir}:{env['PATH']}", HOME=str(tmp_path), PREFIX="/data/data/com.termux/files/usr")
    result = run_script(DOT / "common/bin/chroot-send", "--timeout", "5", env=env)
    assert result.returncode == 0, result.stderr
    argv = capture.read_text()
    assert "-p 22" in argv
    assert "mike@192.168.15.15:/media/mike/HomeII/chrootubuntu/chrootubuntu" in argv


def test_ov33_scrcpyw_rejects_archive_traversal(tmp_path: Path):
    import zipfile
    mod = load_scrcpyw(DOT / "mike_550XDA/bin/scrcpyw")
    archive = tmp_path / "bad.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("../escape", "bad")
    dest = tmp_path / "dest"; dest.mkdir()
    with pytest.raises(ValueError, match="escapes destination"):
        mod.extract_archive(archive, dest)
    assert not (tmp_path / "escape").exists()

def test_ov33_34_raw_traceability_maps_all_assigned_findings():
    import json
    coverage = json.loads((ROOT / "tests/ov33_34_audit_coverage.json").read_text())
    assert set(coverage["OV33"]) == {"SBH-071", "SBH-097", "SBH-098", "SBH-213", "SBH-237", "SBH-238", "SBH-250"}
    assert set(coverage["OV34"]) == {"SBH-021", "SBH-027", "SBH-055", "SBH-077", "SBH-141", "SBH-214", "SBH-215"}
