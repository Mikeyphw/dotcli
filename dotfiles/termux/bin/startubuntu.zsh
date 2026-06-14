#!/data/data/com.termux/files/usr/bin/env zsh
set -euo pipefail

# === Constants ===
UBUNTUPATH="/data/local/tmp/chrootubuntu"
USER="mike"
RUN_GUI_FLAG=false
LOGIN_FLAG=false
VNC_FLAG=false
ROOT_LOGIN_FLAG=false
COMMAND=""
DEBUG_FLAG=false
MOUNTSCRIPT="/data/data/com.termux/files/home/.termux/boot/chroot-mounts.sh"
TERMUX__HOME="${HOME:-/data/data/com.termux/files/home}"
LOG_FILE="$TERMUX__HOME/chroot_setup.log"
TERMUXX11="$HOME/.local/bin/termux-x11.sh"

# === Logging ===
log() {
  local msg="${1:-}"
  local timestamp
  timestamp="$(date '+%Y-%m-%d %H:%M:%S')"
  echo "[$timestamp] $msg" >> "$LOG_FILE"
  if [ "$DEBUG_FLAG" = true ]; then
    echo "[$timestamp] $msg"
  fi
}

# === Usage ===
print_usage() {
  cat <<EOF
Usage: $0 [options]

Options:
  --login, -l        Start login shell (zsh) as user '$USER'
  --login-gui, -g    Start login shell and trigger GUI setup
  --root-login, -r   Start login shell as root
  --vnc, -v          Enable VNC environment
  --command, -c CMD  Run custom command inside chroot
  --debug, -d        Enable debug mode (log to console + file)
  --help, -h         Show this help message
EOF
  exit 1
}

# === Environment Sanitization ===
sanitize_env() {
  local exec_home="/root"
  [ "$ROOT_LOGIN_FLAG" = true ] || exec_home="/home/$USER"

  SANITIZED_ENV=(
    "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
    "HOME=$exec_home"
    "USER=$EXEC_USER"
    "SHELL=/usr/bin/zsh"
    "TERM=xterm-256color"
    "LANG=C.UTF-8"
    "LC_ALL=C.UTF-8"
  )

  if [ "$RUN_GUI_FLAG" = true ]; then
    SANITIZED_ENV+=(
      "DISPLAY=:0"
      "XDG_RUNTIME_DIR=/tmp"
    )
    export XKB_CONFIG_ROOT="$UBUNTUPATH/usr/share/X11/xkb"
  fi

  if [ "$VNC_FLAG" = true ]; then
    SANITIZED_ENV+=(
      "DISPLAY=:1"
      "VNC_PORT=5901"
    )
  fi

  unset LD_PRELOAD LD_LIBRARY_PATH LD_AUDIT
  unset DISPLAY DBUS_SESSION_BUS_ADDRESS SSH_AUTH_SOCK XAUTHORITY
  unset ANDROID_ROOT EXTERNAL_STORAGE ANDROID_DATA
  unset TERMUX_VERSION TERMUX_APK TERMUX_PKG
  unset PYTHONPATH PERL5LIB RUBYLIB
  unset GIO_EXTRA_MODULES FONTCONFIG_PATH
}

# === Requirements Check ===
check_requirements() {
  log "Checking chroot requirements..."
  if [ ! -d "$UBUNTUPATH" ]; then
    log "❌ Error: Ubuntu path '$UBUNTUPATH' does not exist."
    exit 1
  fi
  if [ ! -x "$UBUNTUPATH/bin/su" ]; then
    log "❌ Error: 'su' binary not found or not executable in chroot."
    exit 1
  fi
  if [ "$ROOT_LOGIN_FLAG" = false ] && ! grep -q "^$USER:" "$UBUNTUPATH/etc/passwd"; then
    log "❌ Error: User '$USER' not found in chroot environment."
    exit 1
  fi
  log "✅ Chroot requirements passed."
}

# === Run GUI Backend ===
run_gui_backend() {
  log "🧠 Preparing GUI environment..."
  export XKB_CONFIG_ROOT="$UBUNTUPATH/usr/share/X11/xkb"
  export XDG_RUNTIME_DIR="${TMPDIR}"
  export CLASSPATH=$(/system/bin/pm path com.termux.x11 | cut -d: -f2)
  /system/bin/app_process / --nice-name=termux-x11 com.termux.x11.CmdEntryPoint :0 &
  log "✅ Termux:X11 backend launched."
}

# === Run Command in Chroot ===
run_chroot_command() {
  local EXEC_USER="$USER"
  [ "$ROOT_LOGIN_FLAG" = true ] && EXEC_USER="root"
  EXEC_CMD="${COMMAND:-/usr/bin/zsh}"

  if [ "$RUN_GUI_FLAG" = true ]; then
    log "🖥️ Activating GUI environment..."
    termux-wake-lock
    am start --user 0 -n com.termux.x11/com.termux.x11.MainActivity
    run_gui_backend
    log "✅ GUI environment launched."
    touch "$UBUNTUPATH/home/$USER/.run_gui"
  fi

  if [ "$VNC_FLAG" = true ]; then
    log "🖥️ Activating VNC environment..."
    touch "$UBUNTUPATH/home/$USER/.run_vnc"
  fi

  sanitize_env
  log "🔧 Executing in chroot as $EXEC_USER: $EXEC_CMD"

  sudo env -i "${SANITIZED_ENV[@]}" \
    busybox chroot "$UBUNTUPATH" /bin/su - "$EXEC_USER" -c "$EXEC_CMD"

  local EXIT_CODE=$?
  if [ $EXIT_CODE -ne 0 ]; then
    log "❌ Command failed with exit code $EXIT_CODE"
    exit $EXIT_CODE
  fi
  log "✅ Command executed successfully."
}

# === Argument Parsing ===
while [[ $# -gt 0 ]]; do
  case "$1" in
    --login|-l) LOGIN_FLAG=true; shift ;;
    --login-gui|-g) RUN_GUI_FLAG=true; LOGIN_FLAG=true; shift ;;
    --root-login|-r) ROOT_LOGIN_FLAG=true; LOGIN_FLAG=true; shift ;;
    --vnc|-v) VNC_FLAG=true; shift ;;
    --command|-c)
      shift; [ $# -eq 0 ] && { log "❌ Error: --command requires argument."; print_usage; }
      COMMAND="$1"; shift
      while [[ $# -gt 0 && ! "$1" =~ ^- ]]; do COMMAND+=" $1"; shift; done ;;
    --debug|-d) DEBUG_FLAG=true; shift ;;
    --help|-h) print_usage ;;
    *) log "❌ Unknown option: $1"; print_usage ;;
  esac
done

# === Safety Checks ===
if [ -z "$COMMAND" ] && [ "$LOGIN_FLAG" = false ] && [ "$VNC_FLAG" = false ]; then
  log "❌ Error: No valid execution mode specified."
  print_usage
fi

# === Pre-Chroot Setup ===
sudo bash -c "busybox mount -o remount,dev,suid /data"

if [ -x "$MOUNTSCRIPT" ]; then
  log "🔗 Running mount script: $MOUNTSCRIPT"
  sudo bash "$MOUNTSCRIPT"
else
  log "⚠️ Mount script not found or not executable."
fi

# === Run Chroot ===
log "🚀 Starting chroot session..."
if run_chroot_command; then
  log "✅ Chroot session exited cleanly."
else
  log "⚠️ Chroot session exited with errors."
fi

# === Cleanup ===
if [ "$RUN_GUI_FLAG" = true ]; then
  log "🧹 Cleaning up GUI session..."
  termux-wake-unlock
  sudo pkill termux-x11 || log "⚠️ Could not kill termux-x11"
  log "✅ GUI cleanup complete."
fi
