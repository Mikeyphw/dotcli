#!/bin/bash

WATCH_DIR="$TERMUX__HOME/.zsh-env"
TMP_PATH="${TMPDIR:-/tmp}"
QUEUE="$TMP_PATH/zsh-env-sync.queue"
LOCK="$TMP_PATH/zsh-env-sync.lock"
LOG="$TMP_PATH/zsh-env-sync.log"
BATCH_INTERVAL=10  # seconds
FLAG_DIR="GDBackup:/zsh-sync-flags"
RCCONFIG="$TERMUX__HOME/.config/rclone/rclone.conf"
USER=$(whoami)

# Ensure queue and log file exist
touch "$QUEUE"
touch "$LOG"

log() {
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" >> "$LOG"
}

run_rclone() {
  log "🔧 Running: rclone $*"
  rclone "$@" >> "$LOG" 2>&1
  local status=$?
  if [[ $status -ne 0 ]]; then
    log "❌ rclone command failed with exit code $status"
  else
    log "✅ rclone command completed successfully"
  fi
}

inotifywait -m --format '%w %e %f' --recursive -e modify,create,delete "$WATCH_DIR" |
while read path action file; do
  [[ "$file" == *.partial || "$file" == *.swp ]] && continue

  FULL_PATH="${path}${file}"
  log "Detected $action on $file in $path"

  # Normalize action
  if [[ "$action" == *CREATE* ]]; then
    ACTION_TYPE="CREATE"
  elif [[ "$action" == *MODIFY* ]]; then
    ACTION_TYPE="MODIFY"
  elif [[ "$action" == *DELETE* ]]; then
    ACTION_TYPE="DELETE"
  else
    ACTION_TYPE="UNKNOWN"
  fi

  echo "$FULL_PATH|$ACTION_TYPE" >> "$QUEUE"

  if [[ ! -f "$LOCK" ]]; then
    touch "$LOCK"

    (
      sleep "$BATCH_INTERVAL"
      log "⏳ Processing batched syncs..."

      declare -A file_actions
      uploaded_files=()

      while IFS="|" read -r queued_file queued_action; do
        [[ -z "$queued_file" || -z "$queued_action" ]] && continue
        file_actions["$queued_file"]="$queued_action"
      done < "$QUEUE"

      for file in "${!file_actions[@]}"; do
        action="${file_actions[$file]}"
        rel_path="${file#$WATCH_DIR/}"
        remote_dir="GDBackup:/zsh-env/$(dirname "$rel_path")"

        case "$action" in
          CREATE|MODIFY)
            if [[ -d "$file" ]]; then
              log "📁 Temporarily setting directory permissions to 766: $file"
              if ! sudo chmod 766 "$file"; then
                log "❌ Failed to set temporary directory permissions for $file"
                continue
              fi
            elif [[ -f "$file" ]]; then
              log "📄 Temporarily setting file permissions to 777: $file"
              if ! sudo chmod 777 "$file"; then
                log "❌ Failed to set temporary file permissions for $file"
                continue
              fi
            else
              log "⚠️ Skipping unknown file type: $file"
              continue
            fi

            log "📤 Syncing: $file → $remote_dir"
            run_rclone copy "$file" "$remote_dir" --verbose  --create-empty-src-dirs --config "$RCCONFIG"
            uploaded_files+=("$rel_path")

            # Restore permissions
            if [[ -d "$file" ]]; then
              log "🔧 Restoring directory permissions to 755: $file"
              sudo chmod 755 "$file" || log "❌ Failed to restore directory permissions for $file"
            elif [[ -f "$file" ]]; then
              log "🔧 Restoring file permissions to 644: $file"
              sudo chmod 644 "$file" || log "❌ Failed to restore file permissions for $file"
            fi
            ;;
          DELETE)
            remote_path="GDBackup:/zsh-env/$rel_path"
            log "🗑️ Removing file: $remote_path"
            run_rclone delete "$remote_path" --verbose  --config "$RCCONFIG"
            ;;
          *)
            log "❓ Unknown action '$action' for file '$file'"
            ;;
        esac
      done

      PLATFORM_FLAG="${ENV_PLATAFORM}.waiting"
      if rclone ls "$FLAG_DIR" --config "$RCCONFIG" | grep -q "^.*${PLATFORM_FLAG}$"; then
        log "🔄 Flag '$PLATFORM_FLAG' detected. Creating local backup before syncing..."

        BACKUP_ARCHIVE="$TMP_PATH/${ENV_PLATAFORM}.tar.gz"
        rm -f "$BACKUP_ARCHIVE"

        if sudo tar -czf "$BACKUP_ARCHIVE" -C "$(dirname "$WATCH_DIR")" "$(basename "$WATCH_DIR")"; then
          log "✅ Local backup archive created: $BACKUP_ARCHIVE"
          run_rclone copyto "$BACKUP_ARCHIVE" "$FLAG_DIR/${ENV_PLATAFORM}.tar.gz" --config "$RCCONFIG" --verbose
          log "📤 Backup uploaded to $FLAG_DIR/${ENV_PLATAFORM}.tar.gz"
        else
          log "❌ Failed to create local backup archive"
        fi

        rm -f "$BACKUP_ARCHIVE"

        exclude_args=()
        for f in "${uploaded_files[@]}"; do
          exclude_args+=(--exclude "$f")
        done

        log "🔁 Syncing remote to local..."
        run_rclone sync "GDBackup:/zsh-env" "$WATCH_DIR" --config "$RCCONFIG" --verbose  "${exclude_args[@]}"
        run_rclone delete "$FLAG_DIR/$PLATFORM_FLAG" --config "$RCCONFIG" --verbose
        log "✅ Remote-to-local sync completed."

        log "🔧 Restoring local permissions after remote sync..."
        find "$WATCH_DIR" -type f | while read -r f; do
          sudo chown $USER "$f" && log "✅ Set file ownership to $USER: $f" || log "❌ Failed to set file ownership: $f"
          sudo chmod 644 "$f" && log "✅ Set file permission 644: $f" || log "❌ Failed to set file permission: $f"
        done
        find "$WATCH_DIR" -type d | while read -r d; do
          sudo chown $USER "$d" && log "✅ Set directory ownership to $USER: $d" || log "❌ Failed to set directory ownership: $f"
          sudo chmod 755 "$d" && log "✅ Set directory permission 755: $d" || log "❌ Failed to set directory permission: $d"
        done
      else
        log "🚫 No sync flag '$PLATFORM_FLAG' found. Skipping remote-to-local sync."
      fi

      if [[ "$ENV_PLATAFORM" == "pc" ]]; then
        FLAG_FILE="termux.waiting"
      else
        FLAG_FILE="pc.waiting"
      fi

      if ! rclone ls "$FLAG_DIR" --config "$RCCONFIG" | grep -q "^.*${FLAG_FILE}$"; then
        log "🚩 Creating flag file: $FLAG_FILE in $FLAG_DIR"
        echo "sync pending" > "$TMP_PATH/$FLAG_FILE"
        run_rclone copy "$TMP_PATH/$FLAG_FILE" "$FLAG_DIR" --verbose  --config "$RCCONFIG"
        rm -f "$TMP_PATH/$FLAG_FILE"
      else
        log "✅ Flag file already exists: $FLAG_FILE"
      fi

      rm -f "$QUEUE" "$LOCK"
      log "🧹 Cleanup complete. Waiting for next batch..."
    ) &
  fi
done
