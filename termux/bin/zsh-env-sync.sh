#!/data/data/com.termux/files/usr/bin/bash

# === CONFIG ===
REMOTE="GDBackup:/zsh-env"
LOCAL="$HOME/.zsh-env"
BACKUP_DIR="$HOME/.zsh-env-backups"
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
BACKUP_PATH="$BACKUP_DIR/zsh-env-backup-$TIMESTAMP"
CACHE_DIR="$HOME/.cache/rclone/bisync"
CACHE_PREFIX="GDBackup_zsh-env..home_mike_.zsh-env"  # adjust if needed

# === ENV DETECTION ===
if command -v termux-toast &> /dev/null; then
  SYNC_FILE="/data/local/tmp/last_zsh_sync"
else
  SYNC_FILE="$HOME/.last_zsh_sync"
fi

# === STEP 1: Create Backup ===
mkdir -p "$BACKUP_DIR"
cp -a "$LOCAL" "$BACKUP_PATH"

# === STEP 2: Prune Old Backups (keep only 2 newest) ===
ls -1dt "$BACKUP_DIR"/zsh-env-backup-* 2>/dev/null | tail -n +3 | xargs -r rm -rf

# === STEP 3: Determine if --resync is needed ===
NEED_RESYNC=false
if [ ! -f "$CACHE_DIR/${CACHE_PREFIX}.path1.lst" ] || [ ! -f "$CACHE_DIR/${CACHE_PREFIX}.path2.lst" ]; then
  NEED_RESYNC=true
fi

# === STEP 4: Run Bisync Quietly ===
CMD=(
  rclone bisync "$REMOTE" "$LOCAL"
  --create-empty-src-dirs
  --compare modtime,checksum
  --resilient
)

if [ "$NEED_RESYNC" = true ]; then
  CMD+=(--resync)
fi

# Run quietly, capture errors
if ! "${CMD[@]}" &> /dev/null; then
  echo "❌ Sync failed."
  exit 1
fi

# === STEP 5: Determine if Notification is Needed ===
SHOW_NOTIFICATION=false
if [ ! -f "$SYNC_FILE" ]; then
  SHOW_NOTIFICATION=true
else
  LAST_SYNC=$(stat -c %Y "$SYNC_FILE")
  NOW=$(date +%s)
  DIFF=$((NOW - LAST_SYNC))
  if [ "$DIFF" -ge 7200 ]; then  # 2 hours = 7200 seconds
    SHOW_NOTIFICATION=true
  fi
fi

# === STEP 6: Update Sync Timestamp ===
sudo touch "$SYNC_FILE"

# === STEP 7: Notify Success (if needed) ===
if [ "$SHOW_NOTIFICATION" = true ]; then
  if command -v termux-toast &> /dev/null; then
    termux-toast "✅ .zsh-env synced successfully"
  elif command -v notify-send &> /dev/null; then
    notify-send "✅ .zsh-env sync complete"
  else
    echo "✅ .zsh-env sync complete"
  fi
fi
