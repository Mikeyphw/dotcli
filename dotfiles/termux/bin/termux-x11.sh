#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
UBUNTU="${TERMUX_X11_CHROOT:-/data/local/tmp/chrootubuntu}"; DISPLAY_NUM="${TERMUX_X11_DISPLAY:-:1}"
RUNTIME_TMPDIR="${TMPDIR:-$UBUNTU/tmp}"
export XKB_CONFIG_ROOT="$UBUNTU/usr/share/X11/xkb" XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-$RUNTIME_TMPDIR}"
export CLASSPATH="$(/system/bin/pm path com.termux.x11 | cut -d: -f2)"
prior_selinux="$(getenforce 2>/dev/null || true)"; changed_selinux=0; pid=''
cleanup(){ [[ -n "$pid" ]] && kill "$pid" 2>/dev/null || true; [[ "$changed_selinux" == 1 ]] && su -c 'setenforce 1' >/dev/null 2>&1 || true; }
trap cleanup EXIT INT TERM
if [[ "$prior_selinux" == Enforcing ]]; then command -v su >/dev/null || { echo "root required to change SELinux" >&2; exit 1; }; su -c 'setenforce 0'; changed_selinux=1; fi
/system/bin/app_process / --nice-name=termux-x11 com.termux.x11.CmdEntryPoint "$DISPLAY_NUM" & pid=$!; wait "$pid"
