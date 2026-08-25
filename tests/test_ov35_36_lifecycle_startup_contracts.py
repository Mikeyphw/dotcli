from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOTFILES = ROOT / "dotfiles"

def text(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_audit_coverage_exact():
    coverage = json.loads(text("tests/fixtures/ov35_36_audit_coverage.json"))
    assert len(coverage["OV35"]) == 22
    assert len(set(coverage["OV35"])) == 22
    assert len(coverage["OV36"]) == 16
    assert len(set(coverage["OV36"])) == 16


def test_mount_lifecycle_is_owned_not_global():
    sd = text("dotfiles/termux/bin/sdmount.sh")
    assert "trap cleanup" in sd and "owned" in sd.lower()
    assert "No Dotcli ownership state" in sd and "mount_id" in sd
    assert "Refusing to unmount replacement/unowned mount" in sd
    rc = text("dotfiles/termux/bin/rclone_mount.sh")
    assert "STATE_FILE" in rc and "refusing global unmount" in rc
    assert "rclone mount did not become ready" in rc
    assert "Refusing to replace pre-existing mount" in rc
    tasker = text("dotfiles/termux/tasker/mount.sh")
    assert "destination already mounted; refusing unowned mount" in tasker
    assert " mv " not in tasker and "mv \"" not in tasker


def test_global_state_restore_and_process_ownership():
    tx = text("dotfiles/termux/bin/termux-x11.sh")
    assert "prior_selinux" in tx and "setenforce 1" in tx and "trap cleanup" in tx
    launch = text("dotfiles/termux/bin/launch-termux-x11.sh")
    assert "WAKE" in launch.upper() and "trap cleanup" in launch
    assert "pkill" not in launch
    start = text("dotfiles/termux/bin/startubuntu.zsh")
    assert "DATA_MOUNT_OPTS" in start and "DATA_REMOUNTED" in start
    assert "GUI_PID" in start and "GUI_MARKER" in start and "VNC_MARKER" in start
    assert "pkill termux-x11" not in start
    compat = text("dotfiles/termux/bin/start-ubuntu")
    assert "exec \"$launcher\" \"$@\"" in compat
    assert "mount -o remount" not in compat and "pkill" not in compat


def test_adb_lock_agent_and_autostart_lifecycles():
    adb = text("dotfiles/termux/bin/grant_permission.sh")
    assert "service.adb.tcp.port" in adb and "restore" in adb.lower() and "trap" in adb
    lock = text("dotfiles/termux/bin/check-in-use.sh")
    assert "kill -0 \"$old_pid\"" in lock and "rm -f -- \"$LOCK_FILE\"" in lock
    gitssh = text("dotfiles/termux/bin/gitssh")
    assert "ssh-agent -k" in gitssh and "trap cleanup" in gitssh
    auto = text("dotfiles/termux/home_sourcing/autostart.sh")
    assert "pkill" not in auto
    assert "/sdcard/.tmp-dir" not in auto and "/sdcard/.tmp-cmd" not in auto
    for rel in ["dotfiles/mike_550XDA/bin/watch_Downloads", "dotfiles/mike_work/bin/watch_Downloads"]:
        s = text(rel)
        assert "inotifywait -r" not in s
        assert "moved_to" in s and "dotcli-watch-downloads.$$" in s


def test_termux_uid_mutation_is_fail_closed_on_unsupported_host():
    change = text("dotfiles/termux/bin/change_uuid")
    assert "disabled on Termux" in change
    assert "exit 78" in change
    assert "usermod" not in change and "chown -R" not in change


def test_chroot_setup_tracks_only_owned_mounts_and_preflights_root():
    s = text("dotfiles/chroot-setup/setup.py")
    assert "def root_run" in s and "root access is required" in s
    assert "owned_mounts" in s and "atexit.register(cleanup_owned_mounts)" in s
    assert "if is_mounted(target):" in s
    for rel in ["dotfiles/mike_550XDA/bin/chroot_manjaro", "dotfiles/mike_work/bin/chroot_manjaro"]:
        cm = text(rel)
        assert "tmux has-session" in cm and cm.index("tmux has-session") < cm.index("trap cleanup")
        assert "choose_nbd" in cm and "/sys/class/block/nbd*" in cm
        assert "owned_nbd" in cm and "owned_root" in cm
        assert "qemu-nbd --disconnect \"/dev/nbd0\"" not in cm


def test_wallblur_and_yz_have_bounded_cleanup():
    wall = text("dotfiles/common/bin/wallblur")
    assert wall.startswith("#!/usr/bin/env python3")
    assert "30000" in wall and "timeout_add_seconds(30" in wall
    assert "os.replace(name, STATE_FILE)" in wall
    assert 'panic_active = current_uri == panic_uri' in wall
    yz = text("dotfiles/common/bin/yz")
    assert "trap 'rm -f -- \"$chooser_file\"' EXIT INT TERM HUP" in yz
    assert '(( rc == 0 )) || return "$rc"' in yz


@pytest.mark.parametrize("folder,host", [
    ("termux", "termux"), ("termux_root", "termux_root"), ("chroot", "chroot_env"),
    ("chroot_env", "chroot_env"), ("manjaro_chroot", "manjaro_chroot"),
    ("mike_550XDA", "mike_550XDA"), ("mike_work", "mike_work"), ("mike_androidos", "mike_androidos"),
])
def test_bootstrap_uses_current_runtime_and_explicit_host(folder: str, host: str):
    s = text(f"dotfiles/{folder}/sourcing.sh")
    assert "generated/zsh/current.zsh" in s
    assert ".common-env" not in s and "generated/zsh/zshrc" not in s
    assert host in s
    assert "/home/mike" not in s and "/data/data/com.termux" not in s


def test_active_zshrcs_do_not_source_retired_generated_runtime():
    for rel in [
        "dotfiles/termux/zshrc.sh", "dotfiles/termux_root/zshrc.sh", "dotfiles/chroot/zshrc.sh",
        "dotfiles/mike_550XDA/zshrc.sh", "dotfiles/mike_work/zshrc.sh",
        "dotfiles/mike_550XDA/.zshrc", "dotfiles/mike_work/.zshrc", "dotfiles/mike_androidos/.zshrc",
    ]:
        s = text(rel)
        assert "generated/zsh/current.zsh" in s
        assert "generated/zsh/zshrc" not in s


def test_optional_tools_and_paths_are_idempotent_and_guarded():
    env = text("dotfiles/common/sourcing/10-zsh-env.zsh")
    assert 'path=("${(@)path:#$1}")' in env
    assert 'fpath=("${(@)fpath:#$1}")' in env
    fzf = text("dotfiles/common/sourcing/fzf.zsh")
    assert "$+commands[fzf]" in fzf and "/home/mike" not in fzf
    zoxide = text("dotfiles/common/sourcing/zoxide.zsh")
    assert zoxide.startswith("(( $+commands[zoxide] )) || return 0")
    rust = text("dotfiles/common/sourcing/rust-utils.zsh")
    assert 'GNU_DIR="${PREFIX:-/usr}/bin"' in rust
    assert '[[ -x "$RUST_DIR/$tool" || -x "$GNU_DIR/$tool" ]] || continue' in rust
    aliases = text("dotfiles/termux/home_sourcing/aliases.sh")
    assert 'alias_if_file termuxx11 "$HOME/.local/bin/launch-termux-x11.sh"' in aliases
    # Startup fragments must not contain empty compound blocks: these are syntax errors in zsh/bash.
    assert "if have start-ubuntu; then\nfi" not in aliases
    assert "if have nala; then\nfi" not in aliases


def test_legacy_dotsync_and_direct_zshrc_theme_authorities_removed():
    for rel in ["dotfiles/common/bin/dotsync_hook.sh", "dotfiles/common/bin/dotsync-zsh-init.zsh", "dotfiles/common/bin/dtf_check_and_run.zsh"]:
        s = text(rel)
        assert "dotcli rsync sync --all-hosts" in s
        assert "$DOTFILES/bin/dotsync" not in s
    assert ".zshrc" not in text("dotfiles/termux/bin/chthm")
    assert ".zshrc" not in text("dotfiles/common/config/yazi/install-yazi-prompt.sh")
    omp = text("dotfiles/common/bin/omp-theme")
    assert "env.yaml" in omp and "home_sourcing/exports.sh" not in omp
    assert "or \"mike_550XDA\"" not in omp
    assert "os.fchmod" in omp and "os.replace(name, path)" in omp
    omp_set = text("dotfiles/common/bin/omp-set-theme")
    assert "EXPORTS_FILE" not in omp_set and '"$OMP_THEME_BIN" --set' in omp_set


def test_omp_theme_set_is_atomic_and_preserves_mode(tmp_path: Path):
    dotfiles = tmp_path / "dotfiles"
    (dotfiles / "bin").mkdir(parents=True)
    manifest = dotfiles / "bin/env.yaml"
    manifest.write_text('''env:\n  testhost__OMP_THEME:\n    enabled: true\n    name: OMP_THEME\n    value: '\"${OMP_THEME:-old.omp.json}\"'\n''', encoding="utf-8")
    manifest.chmod(0o640)
    script = ROOT / "dotfiles/common/bin/omp-theme"
    env = os.environ.copy(); env.update(DOTFILES=str(dotfiles), DOTCLI_CURRENT_HOST="testhost")
    cp = subprocess.run([os.fspath(script), "--set", "new.omp.json"], env=env, text=True, capture_output=True)
    assert cp.returncode == 0, cp.stderr
    assert "new.omp.json" in manifest.read_text(encoding="utf-8")
    assert manifest.stat().st_mode & 0o777 == 0o640
