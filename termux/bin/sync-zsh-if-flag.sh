#!/bin/bash

# Configuration
REMOTE_FLAG_DIR="GDBackup:/zsh-sync-flags"
REMOTE_SYNC_DIR="GDBackup:/zsh-env"
LOCAL_SYNC_DIR="$HOME/.zsh-env"
TMP_PATH="${TMPDIR:-/tmp}"
LOG="$TMP_PATH/zsh-env-sync-check.log"
USER=$(whoami)
# Logging function
log() {
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" >> "$LOG"
}

# Determine flag file name
FLAG_FILE="${ENV_PLATAFORM}.waiting"
ARCHIVE_NAME="${ENV_PLATAFORM}.tar.gz"
ARCHIVE_PATH="$TMP_PATH/$ARCHIVE_NAME"

log "🔍 Checking for flag file: $FLAG_FILE in $REMOTE_FLAG_DIR"
log "🔍 Checking if local sync directory exists: $LOCAL_SYNC_DIR"

# Check if sync is needed (flag exists OR local dir missing)
NEED_SYNC=false
if rclone ls "$REMOTE_FLAG_DIR" | grep -q "^.*${FLAG_FILE}$"; then
  log "✅ Flag file found."
  NEED_SYNC=true
elif [[ ! -d "$LOCAL_SYNC_DIR" ]]; then
  log "📁 Local sync directory missing."
  NEED_SYNC=true
else
  log "🚫 No sync needed."
fi

if [[ "$NEED_SYNC" == true ]]; then
  # Create archive of current local sync directory
  log "📦 Creating archive: $ARCHIVE_PATH from $LOCAL_SYNC_DIR"
  tar -czf "$ARCHIVE_PATH" -C "$LOCAL_SYNC_DIR" .
  log "✅ Archive created."

  # Upload archive to remote flags directory
  log "📤 Uploading archive to $REMOTE_FLAG_DIR"
  rclone copyto "$ARCHIVE_PATH" "$REMOTE_FLAG_DIR/$ARCHIVE_NAME"
  log "✅ Archive uploaded."

  # Start sync
  log "🚀 Starting sync: $REMOTE_SYNC_DIR → $LOCAL_SYNC_DIR"
  rclone sync "$REMOTE_SYNC_DIR" "$LOCAL_SYNC_DIR"
  log "✅ Sync completed."

  # Set permissions using sudo
  log "🔧 Setting permissions in $LOCAL_SYNC_DIR with sudo"
  sudo find "$LOCAL_SYNC_DIR" -type f -exec chown $USER {} +
  sudo find "$LOCAL_SYNC_DIR" -type d -exec chown $USER {} +
  sudo find "$LOCAL_SYNC_DIR" -type f -exec chmod 644 {} +
  sudo find "$LOCAL_SYNC_DIR" -type d -exec chmod 755 {} +
  log "✅ Permissions updated."

  # Delete the flag file if it existed
  if rclone ls "$REMOTE_FLAG_DIR" | grep -q "^.*${FLAG_FILE}$"; then
    log "🧹 Removing flag file: $FLAG_FILE from $REMOTE_FLAG_DIR"
    rclone delete "$REMOTE_FLAG_DIR/$FLAG_FILE"
    log "✅ Flag file deleted."
  fi

  # Notify user based on platform
  if [[ "$ENV_PLATAFORM" == "termux" ]]; then
    termux-toast "✅ zsh-env synced & cleaned"
  elif command -v notify-send &>/dev/null; then
    notify-send "ZSH Env Sync" "✅ zsh-env synced & cleaned"
  fi
fi
