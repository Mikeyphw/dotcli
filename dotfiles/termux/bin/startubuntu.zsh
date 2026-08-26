#!/data/data/com.termux/files/usr/bin/env zsh
set -euo pipefail
UBUNTUPATH="${UBUNTUPATH:-/data/local/tmp/chrootubuntu}"; USER="${CHROOT_USER:-mike}"
CHROOT_TMPDIR="${CHROOT_TMPDIR:-${TMPDIR:-/tmp}}"
RUN_GUI_FLAG=false; LOGIN_FLAG=false; VNC_FLAG=false; ROOT_LOGIN_FLAG=false; COMMAND=""; DEBUG_FLAG=false
MOUNTSCRIPT="${MOUNTSCRIPT:-$HOME/.termux/boot/chroot-mounts.sh}"; LOG_FILE="${HOME}/chroot_setup.log"
GUI_PID=""; WAKE_OWNED=false; GUI_MARKER=""; VNC_MARKER=""; DATA_REMOUNTED=false
DATA_MOUNT_OPTS="$(awk '$2=="/data"{print $4;exit}' /proc/mounts 2>/dev/null || true)"
log(){ local ts="$(date '+%F %T')"; print -r -- "[$ts] ${1:-}" >>"$LOG_FILE"; $DEBUG_FLAG && print -r -- "[$ts] ${1:-}" || true; }
usage(){ cat <<EOF
Usage: ${0:t} [--login|-l] [--login-gui|-g] [--root-login|-r] [--vnc|-v] [--debug|-d] [--command|-c CMD [ARG...]]
EOF
}
cleanup(){
  local rc=$?
  [[ -n "$GUI_MARKER" ]] && rm -f -- "$GUI_MARKER"
  [[ -n "$VNC_MARKER" ]] && rm -f -- "$VNC_MARKER"
  if [[ -n "$GUI_PID" ]] && kill -0 "$GUI_PID" 2>/dev/null; then kill "$GUI_PID" 2>/dev/null || true; wait "$GUI_PID" 2>/dev/null || true; fi
  $WAKE_OWNED && termux-wake-unlock >/dev/null 2>&1 || true
  if $DATA_REMOUNTED && [[ -n "$DATA_MOUNT_OPTS" ]]; then sudo busybox mount -o "remount,$DATA_MOUNT_OPTS" /data >/dev/null 2>&1 || log "warning: could not restore /data mount options"; fi
  return $rc
}
trap cleanup EXIT INT TERM
while (( $# )); do
 case "$1" in
  --login|-l) LOGIN_FLAG=true; shift;; --login-gui|-g) RUN_GUI_FLAG=true; LOGIN_FLAG=true; shift;;
  --root-login|-r) ROOT_LOGIN_FLAG=true; LOGIN_FLAG=true; shift;; --vnc|-v) VNC_FLAG=true; shift;;
  --command|-c)
    shift
    (( $# )) || { usage >&2; exit 2; }
    if (( $# == 1 )); then
      # Preserve the historical `-c "shell pipeline"` form.
      COMMAND="$1"
    else
      # Also support natural argv such as `-c rg -n --hidden pattern .`.
      command_parts=()
      local_arg=""
      for local_arg in "$@"; do command_parts+=("${(q)local_arg}"); done
      COMMAND="${(j: :)command_parts}"
    fi
    shift $#
    ;;
  --debug|-d) DEBUG_FLAG=true; shift;; --help|-h) usage; exit 0;; *) print -u2 "Unknown option: $1"; usage >&2; exit 2;; esac
done
[[ -d "$UBUNTUPATH" && -x "$UBUNTUPATH/bin/su" ]] || { print -u2 "Invalid chroot: $UBUNTUPATH"; exit 1; }
if [[ -n "$DATA_MOUNT_OPTS" ]] && [[ ",$DATA_MOUNT_OPTS," != *,dev,* || ",$DATA_MOUNT_OPTS," != *,suid,* ]]; then
  sudo busybox mount -o remount,dev,suid /data; DATA_REMOUNTED=true
fi
[[ ! -x "$MOUNTSCRIPT" ]] || sudo bash "$MOUNTSCRIPT"
if $RUN_GUI_FLAG; then
  termux-wake-lock; WAKE_OWNED=true
  am start --user 0 -n com.termux.x11/com.termux.x11.MainActivity >/dev/null
  export CLASSPATH=$(/system/bin/pm path com.termux.x11 | cut -d: -f2)
  /system/bin/app_process / --nice-name=dotcli-termux-x11 com.termux.x11.CmdEntryPoint :0 & GUI_PID=$!
  GUI_MARKER="$UBUNTUPATH/home/$USER/.run_gui"; touch "$GUI_MARKER"
fi
if $VNC_FLAG; then VNC_MARKER="$UBUNTUPATH/home/$USER/.run_vnc"; touch "$VNC_MARKER"; fi
[[ "$CHROOT_TMPDIR" == /* ]] || CHROOT_TMPDIR="/$CHROOT_TMPDIR"
sudo mkdir -p -- "$UBUNTUPATH$CHROOT_TMPDIR" >/dev/null 2>&1 || true
sudo chmod 1777 -- "$UBUNTUPATH$CHROOT_TMPDIR" >/dev/null 2>&1 || true
EXEC_USER="$USER"; $ROOT_LOGIN_FLAG && EXEC_USER=root
EXEC_CMD="${COMMAND:-/usr/bin/zsh}"
exec_home="/home/$USER"; $ROOT_LOGIN_FLAG && exec_home=/root
env_args=("PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin" "HOME=$exec_home" "USER=$EXEC_USER" "SHELL=/usr/bin/zsh" "TERM=xterm-256color" "LANG=C.UTF-8" "LC_ALL=C.UTF-8")
$RUN_GUI_FLAG && env_args+=("DISPLAY=:0" "TMPDIR=$CHROOT_TMPDIR" "XDG_RUNTIME_DIR=$CHROOT_TMPDIR")
$VNC_FLAG && env_args+=("DISPLAY=:1" "VNC_PORT=5901")
log "Starting chroot as $EXEC_USER"
sudo env -i "${env_args[@]}" busybox chroot "$UBUNTUPATH" /bin/su - "$EXEC_USER" -c "$EXEC_CMD"
