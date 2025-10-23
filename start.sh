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
PATH="$PATH:/data/adb/modules/busybox-ndk/system/xbin"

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

  log "✅ Sanitized env vars: ${SANITIZED_ENV[*]}"

  unset LD_PRELOAD LD_LIBRARY_PATH LD_AUDIT
  unset DISPLAY DBUS_SESSION_BUS_ADDRESS SSH_AUTH_SOCK XAUTHORITY
  unset ANDROID_ROOT EXTERNAL_STORAGE ANDROID_DATA
  unset TERMUX_VERSION TERMUX_APK TERMUX_PKG
  unset PYTHONPATH PERL5LIB RUBYLIB
  unset GIO_EXTRA_MODULES FONTCONFIG_PATH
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

run_chroot_command() {
  local EXEC_USER="$USER"
  [ "$ROOT_LOGIN_FLAG" = true ] && EXEC_USER="root"
  EXEC_CMD="${COMMAND:-/usr/bin/zsh}"

  if [ "$RUN_GUI_FLAG" = true ]; then
    log "🖥️ Activating Termux GUI environment..."
    termux-wake-lock
    am start --user 0 -n com.termux.x11/com.termux.x11.MainActivity
    run_gui_backend
    log "✅ GUI environment launched."
    GUI_FLAG_PATH="$UBUNTUPATH/home/$USER/.run_gui"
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

  sanitize_env
  log "🔧 Executing in chroot as $EXEC_USER: $EXEC_CMD"

  env -i "${SANITIZED_ENV[@]}" \
    chroot "$UBUNTUPATH" /bin/su - "$EXEC_USER" -c "$EXEC_CMD"

  local EXIT_CODE=$?
  if [ $EXIT_CODE -ne 0 ]; then
    log "❌ Command failed with exit code $EXIT_CODE"
    exit $EXIT_CODE
  fi
  log "✅ Command executed successfully."
}

# ---- Argument Parsing ----
while [[ $# -gt 0 ]]; do
  case "$1" in
    --login|-l)
      LOGIN_FLAG=true; shift ;;
    --login-gui|-g)
      RUN_GUI_FLAG=true; LOGIN_FLAG=true; shift ;;
    --root-login|-r)
      ROOT_LOGIN_FLAG=true; LOGIN_FLAG=true; shift ;;
    --vnc|-v)
      VNC_FLAG=true; shift ;;
    --command|-c)
      shift
      if [[ $# -eq 0 ]]; then
        log "❌ Error: --command requires an argument."; print_usage
      fi
      COMMAND="$1"; shift
      while [[ $# -gt 0 && ! "$1" =~ ^- ]]; do
        COMMAND+=" $1"; shift
      done ;;
    *)
      log "❌ Unknown option: $1"; print_usage ;;
  esac
done

if [ -z "$COMMAND" ] && [ "$LOGIN_FLAG" = false ] && [ "$VNC_FLAG" = false ]; then
  log "❌ Error: No valid execution mode specified."; print_usage
fi

# ---- Mount Script ----
if [ -x "$MOUNTSCRIPT" ]; then
  log "🔗 Running mount script: $MOUNTSCRIPT"
  bash "$MOUNTSCRIPT"
  log "✅ Mount script executed."
else
  log "⚠️ Mount script not found or not executable."
fi

# ---- Fix /dev devices ----
fix_dev_nodes() {
  log "🔧 Ensuring essential /dev device nodes exist..."
  mkdir -p "$UBUNTUPATH/dev"
  chmod 755 "$UBUNTUPATH/dev"

  [ -e "$UBUNTUPATH/dev/null" ] || { mknod -m 666 "$UBUNTUPATH/dev/null" c 1 3; log "✅ Created /dev/null"; }
  [ -e "$UBUNTUPATH/dev/zero" ] || { mknod -m 666 "$UBUNTUPATH/dev/zero" c 1 5; log "✅ Created /dev/zero"; }
  [ -e "$UBUNTUPATH/dev/random" ] || { mknod -m 644 "$UBUNTUPATH/dev/random" c 1 8; log "✅ Created /dev/random"; }
  [ -e "$UBUNTUPATH/dev/urandom" ] || { mknod -m 644 "$UBUNTUPATH/dev/urandom" c 1 9; log "✅ Created /dev/urandom"; }
  [ -e "$UBUNTUPATH/dev/tty" ] || { mknod -m 666 "$UBUNTUPATH/dev/tty" c 5 0; log "✅ Created dummy /dev/tty (pseudo TTY)"; }

  mkdir -p "$UBUNTUPATH/dev/pts"
  chmod 755 "$UBUNTUPATH/dev/pts"
  log "✅ Ensured /dev/pts exists"

  if grep -q devpts /proc/filesystems; then
    if ! mountpoint -q "$UBUNTUPATH/dev/pts"; then
      mount -t devpts devpts "$UBUNTUPATH/dev/pts" || log "⚠️ Could not mount devpts"
    fi
  else
    log "⚠️ devpts not available on this system"
  fi

  log "✅ Essential /dev devices prepared."
}
fix_dev_nodes

# ---- Run chroot ----
check_requirements
run_chroot_command
