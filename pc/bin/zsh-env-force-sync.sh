#!/bin/bash

# Configuration
WATCH_DIR="/home/mike/.zsh-env"
TMP_PATH="${TMPDIR:-/tmp}"
LOG="$TMP_PATH/zsh-env-force-sync.log"
FLAG_DIR="GDBackup:/zsh-sync-flags"
REMOTE_DIR="GDBackup:/zsh-env"
RCCONFIG="/home/mike/.config/rclone/rclone.conf"
USER=$(whoami)
ENV_PLATAFORM="${ENV_PLATAFORM:-pc}"  # Default to 'pc' if not set

# Logging
log() {
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG"
}

run_rclone() {
  log "🔧 Running: rclone $*"
  rclone "$@" --config "$RCCONFIG" --verbose 2>&1 | tee -a "$LOG"
  local status=${PIPESTATUS[0]}
  if [[ $status -ne 0 ]]; then
    log "❌ rclone command failed with exit code $status"
  else
    log "✅ rclone command completed successfully"
  fi
}

# Validate direction
DIRECTION="$1"
SKIP_BACKUP="${2:-no}"

if [[ "$DIRECTION" != "push" && "$DIRECTION" != "pull" ]]; then
  echo "Usage: $0 [push|pull] [skip-backup]"
  exit 1
fi

# Create backup before syncing (unless skipped)
if [[ "$SKIP_BACKUP" != "yes" ]]; then
  BACKUP_ARCHIVE="$TMP_PATH/${ENV_PLATAFORM}.tar.gz"
  log "📦 Creating backup archive: $BACKUP_ARCHIVE"
  sudo rm -f "$BACKUP_ARCHIVE"
  if sudo tar -czf "$BACKUP_ARCHIVE" -C "$(dirname "$WATCH_DIR")" "$(basename "$WATCH_DIR")"; then
    log "✅ Archive created"
    run_rclone copyto "$BACKUP_ARCHIVE" "$FLAG_DIR/${ENV_PLATAFORM}.tar.gz"
    log "📤 Backup uploaded to $FLAG_DIR/${ENV_PLATAFORM}.tar.gz"
  else
    log "❌ Failed to create archive"
    exit 1
  fi
  rm -f "$BACKUP_ARCHIVE"
else
  log "⏭️ Skipping backup creation/upload as requested"
fi

# Perform sync excluding files/folders containing fullwidth dot (U+FF0E)
if [[ "$DIRECTION" == "push" ]]; then
  log "🚀 Syncing local → remote (excluding paths with fullwidth dot)"
  run_rclone sync --exclude '*．*' "$WATCH_DIR" "$REMOTE_DIR"
else
  log "⬇️ Syncing remote → local (excluding paths with fullwidth dot)"
  run_rclone sync --exclude '*．*' "$REMOTE_DIR" "$WATCH_DIR"
fi

# Restore permissions
log "🔧 Restoring local permissions"
find "$WATCH_DIR" -type f | while read -r f; do
  sudo chown "$USER" "$f" && sudo chmod 644 "$f"
done
find "$WATCH_DIR" -type d | while read -r d; do
  sudo chown "$USER" "$d" && sudo chmod 755 "$d"
done

log "✅ Force sync [$DIRECTION] completed"
