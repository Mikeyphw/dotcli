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

# Sanitization function
sanitize_env() {
  local exec_home="/root"
  [ "$ROOT_LOGIN_FLAG" = true ] || exec_home="/home/$USER"

  log "🧹 Sanitizing environment before chroot..."

  # Base sanitized env using env -i (clears everything, then sets minimal vars)
  SANITIZED_ENV=(
    "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
    "HOME=$exec_home"
    "USER=$EXEC_USER"
    "SHELL=/usr/bin/zsh"  # Matches your default; change to /bin/bash if preferred
    "TERM=xterm-256color"  # Or whatever your TERM is; ensures proper display
    "LANG=C.UTF-8"         # Or en_US.UTF-8; sets locale safely
    "LC_ALL=C.UTF-8"
  )

  # GUI-specific additions
  if [ "$RUN_GUI_FLAG" = true ]; then
    SANITIZED_ENV+=(
      "DISPLAY=:0"
      "XDG_RUNTIME_DIR=/tmp"  # Matches your existing export; use /tmp for chroot safety
    )
    # Re-export XKB if needed (from your run_gui_backend)
    export XKB_CONFIG_ROOT="$UBUNTUPATH/usr/share/X11/xkb"
  fi

  # VNC-specific additions (assuming standard VNC server on :1; adjust port if needed)
  if [ "$VNC_FLAG" = true ]; then
    SANITIZED_ENV+=(
      "DISPLAY=:1"
      "VNC_PORT=5901"  # Optional: for VNC viewer scripts inside chroot
    )
  fi

  # Log the sanitized vars for debugging
  log "✅ Sanitized env vars: ${SANITIZED_ENV[*]}"

  # Explicitly unset dangerous vars (env -i clears most, but this ensures)
  unset LD_PRELOAD LD_LIBRARY_PATH LD_AUDIT
  unset DISPLAY DBUS_SESSION_BUS_ADDRESS SSH_AUTH_SOCK XAUTHORITY  # Unless GUI/VNC
  unset ANDROID_ROOT EXTERNAL_STORAGE ANDROID_DATA
  unset TERMUX_VERSION TERMUX_APK TERMUX_PKG
  unset PYTHONPATH PERL5LIB RUBYLIB  # If not needed
  unset GIO_EXTRA_MODULES FONTCONFIG_PATH

  # Now, the chroot will use these via env -i below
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

#  if command -v setenforce >/dev/null 2>&1; then
    #setenforce 0 || log "⚠️ Could not disable SELinux (might not be enforced)"
 # fi

  export CLASSPATH=$(/system/bin/pm path com.termux.x11 | cut -d: -f2)
  /system/bin/app_process / --nice-name=termux-x11 com.termux.x11.CmdEntryPoint :0 &
  log "✅ Termux:X11 backend launched."
}

run_chroot_command() {
  local EXEC_USER="$USER"
  [ "$ROOT_LOGIN_FLAG" = true ] && EXEC_USER="root"

  # Set EXEC_CMD if not already (fallback for login)
  EXEC_CMD="${COMMAND:-/usr/bin/zsh}"

  if [ "$RUN_GUI_FLAG" = true ]; then
    log "🖥️ Activating Termux GUI environment..."
    termux-wake-lock
    am start --user 0 -n com.termux.x11/com.termux.x11.MainActivity
    run_gui_backend  # Launch X11 backend (moved here for timing)
    log "✅ GUI environment launched."

    # Trigger GUI flag file
    GUI_FLAG_PATH="$UBUNTUPATH/home/$USER/.run_gui"
    log "🖥️ Triggering GUI setup at $GUI_FLAG_PATH"
    touch "$GUI_FLAG_PATH"
    # chown may not work in Termux; use chmod if needed
    chmod 644 "$GUI_FLAG_PATH" 2>/dev/null || true
  fi

  if [ "$VNC_FLAG" = true ]; then
    log "🖥️ Activating VNC environment..."
    # Add VNC server launch if needed, e.g.:
    # busybox chroot "$UBUNTUPATH" /usr/bin/x11vnc -display :1 -forever -shared &  # Example; adjust
    log "✅ VNC environment prepared."

    # Trigger VNC flag file
    VNC_FLAG_PATH="$UBUNTUPATH/home/$USER/.run_vnc"
    touch "$VNC_FLAG_PATH"
    chmod 644 "$VNC_FLAG_PATH" 2>/dev/null || true
  fi

  # Sanitize env *before* chroot
  sanitize_env

  log "🔧 Executing in chroot as $EXEC_USER: $EXEC_CMD"
  
  # Use env -i to apply sanitized env, then chroot + su
  env -i "${SANITIZED_ENV[@]}" \
    busybox chroot "$UBUNTUPATH" /bin/su - "$EXEC_USER" -c "$EXEC_CMD"
  
  local EXIT_CODE=$?
  if [ $EXIT_CODE -ne 0 ]; then
    log "❌ Command failed with exit code $EXIT_CODE"
    exit $EXIT_CODE
  fi
  log "✅ Command executed successfully."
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
      while [[ $# -gt 0 && ! "$1" =~ ^- ]]; do  # Stop at next option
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

# Optional mount script
if [ -x "$MOUNTSCRIPT" ]; then
  log "🔗 Running mount script: $MOUNTSCRIPT"
  bash "$MOUNTSCRIPT"
  log "✅ Mount script executed."
else
  log "⚠️ Mount script not found or not executable."
fi

check_requirements
run_chroot_command


This script above is the start.sh script called for the one bellow. Help me blend the two together. But, the start.sh script actions should be run with sudo

#!/data/data/com.termux/files/usr/bin/env zsh

set -euo pipefail

# Define paths
CHROOT_BASE="/data/local/tmp/chrootubuntu"
USER_HOME="$CHROOT_BASE/home/mike"
START_SCRIPT="/data/local/tmp/start.sh"
LOG_FILE="$HOME/chroot_setup.log"
TERMUXX11="$HOME/.local/bin/termux-x11.sh"
RUN_GUI=""
sudo bash -c "busybox mount -o remount,dev,suid /data"
# Logging function
log() {
  local msg="${1:-}"
  local timestamp="$(date '+%Y-%m-%d %H:%M:%S')"
  echo "[$timestamp] $msg" >> "$LOG_FILE"
}

# Parse arguments
ARGS=("$@")
for arg in "${ARGS[@]}"; do
  case "$arg" in
    --login-gui|-g)
      log "Login GUI flag detected. Launching termux-x11..."
      RUN_GUI=true
      #sudo bash -c "$TERMUXX11" &>/dev/null &
      #log "termux-x11 launched successfully."
      ;;
  esac
done

log "🚀 Starting chroot session..."
if sudo bash "$START_SCRIPT" "${ARGS[@]}"; then
  log "✅ Chroot session exited cleanly."
else
  log "⚠️ Chroot session exited with errors."
fi

#Cleanup after chroot exit
if [ "$RUN_GUI" = true ]; then
  log "🧹 Cleaning up GUI session..."
  termux-wake-unlock
  sudo pkill termux-x11 || log "⚠️ Could not kill termux-x11 (may not be running)"
  log "✅ GUI cleanup complete."
fi
