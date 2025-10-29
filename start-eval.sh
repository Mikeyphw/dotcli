#!/bin/bash
set -euo pipefail

# Constants
UBUNTUPATH="/data/local/tmp/chrootubuntu"
USER="mike"
RUN_GUI_FLAG=false
LOGIN_FLAG=false
VNC_FLAG=false
ROOT_LOGIN_FLAG=false
COMMAND=""
MOUNTSCRIPT="/data/data/com.termux/files/home/.termux/boot/chroot-mounts.sh"
TERMUX__HOME="${HOME:-/data/data/com.termux/files/home}"
LOG_FILE="$TERMUX__HOME/chroot_setup.log"

# Logging function
log() {
  local msg="${1:-}"
  local timestamp
  timestamp="$(date '+%Y-%m-%d %H:%M:%S')"
  echo "[$timestamp] $msg" >> "$LOG_FILE"
}

print_usage() {
  echo "Usage: $0 [--login|-l] [--login-gui|-g] [--root-login|-r] [--vnc|-v] [--command|-c \"<cmd>\"]"
  echo "  --login, -l        Start login shell (zsh) as user '$USER'"
  echo "  --login-gui, -g    Start login shell and trigger GUI setup"
  echo "  --root-login, -r   Start login shell as root"
  echo "  --vnc, -v          Enable VNC environment"
  echo "  --command, -c      Run custom command inside chroot"
  exit 1
}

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

run_gui_backend() {
  log "🧠 Preparing GUI environment variables and launching X11 backend..."

  export XKB_CONFIG_ROOT="$UBUNTUPATH/usr/share/X11/xkb"
  export XDG_RUNTIME_DIR="${TMPDIR}"

  export CLASSPATH=$(/system/bin/pm path com.termux.x11 | cut -d: -f2)
  /system/bin/app_process / --nice-name=termux-x11 com.termux.x11.CmdEntryPoint :0 &
  log "✅ Termux:X11 backend launched."
}

prepare_chroot_command() {
  local EXEC_USER="$USER"
  [ "$ROOT_LOGIN_FLAG" = true ] && EXEC_USER="root"
  local EXEC_CMD="${COMMAND:-/usr/bin/zsh}"

  if [ "$RUN_GUI_FLAG" = true ]; then
    log "🖥️ Activating Termux GUI environment..."
    termux-wake-lock
    am start --user 0 -n com.termux.x11/com.termux.x11.MainActivity
    run_gui_backend
    log "✅ GUI environment launched."

    GUI_FLAG_PATH="$UBUNTUPATH/home/$USER/.run_gui"
    log "🖥️ Triggering GUI setup at $GUI_FLAG_PATH"
    touch "$GUI_FLAG_PATH"
    chmod 644 "$GUI_FLAG_PATH" 2>/dev/null || true
  fi

  if [ "$VNC_FLAG" = true ]; then
    log "🖥️ Activating VNC environment..."
    log "✅ VNC environment prepared."

    VNC_FLAG_PATH="$UBUNTUPATH/home/$USER/.run_vnc"
    touch "$VNC_FLAG_PATH"
    chmod 644 "$VNC_FLAG_PATH" 2>/dev/null || true
  fi

  log "🔧 Preparing final chroot command for $EXEC_USER: $EXEC_CMD"

  local FINAL_CMD="busybox chroot '$UBUNTUPATH' /bin/su - '$EXEC_USER' -c '$EXEC_CMD'"
  echo "$FINAL_CMD"
}

# Argument parsing
while [[ $# -gt 0 ]]; do
  case "$1" in
    --login|-l)
      LOGIN_FLAG=true
      shift
      ;;
    --login-gui|-g)
      RUN_GUI_FLAG=true
      LOGIN_FLAG=true
      shift
      ;;
    --root-login|-r)
      ROOT_LOGIN_FLAG=true
      LOGIN_FLAG=true
      shift
      ;;
    --vnc|-v)
      VNC_FLAG=true
      shift
      ;;
    --command|-c)
      shift
      if [[ $# -eq 0 ]]; then
        log "❌ Error: --command requires an argument."
        print_usage
      fi
      COMMAND="$1"
      shift
      while [[ $# -gt 0 && ! "$1" =~ ^- ]]; do
        COMMAND+=" $1"
        shift
      done
      ;;
    *)
      log "❌ Unknown option: $1"
      print_usage
      ;;
  esac
done

if [ -z "$COMMAND" ] && [ "$LOGIN_FLAG" = false ] && [ "$VNC_FLAG" = false ]; then
  log "❌ Error: No valid execution mode specified."
  print_usage
fi

if [ -x "$MOUNTSCRIPT" ]; then
  log "🔗 Running mount script: $MOUNTSCRIPT"
  bash "$MOUNTSCRIPT"
  log "✅ Mount script executed."
else
  log "⚠️ Mount script not found or not executable."
fi

check_requirements
prepare_chroot_command
