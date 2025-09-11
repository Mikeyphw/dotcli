#!/usr/bin/env bash
set -euo pipefail

########## Config ##########
CONFIG_FILE="$HOME/.config/folder-watcher/config.json"
TMPPATH="${TMPDIR:-/tmp}"
USER="$(whoami)"
BATCH_INTERVAL=5
LOG_DIR="$TMPPATH/dir-watcher"
mkdir -p "$LOG_DIR"

########## Helpers ##########
normalize_watchdir() { echo "$1" | tr '/' '_'; }
log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" >> "$LOG"; }
run_rclone() { rclone "$@" --config "$HOME/.config/rclone/rclone.conf"; }

backup_local_state() {
    [[ "$DO_BACKUP" != "yes" ]] && return
    TIMESTAMP=$(date '+%Y%m%d-%H%M%S')
    BACKUP_ARCHIVE="$BACKUPDIR/${PLATFORM}-${TIMESTAMP}.tar.gz"
    mkdir -p "$BACKUPDIR"
    log "📦 Creating local backup: $BACKUP_ARCHIVE"
    tar -czf "$BACKUP_ARCHIVE" -C "$(dirname "$WATCH_DIR")" "$(basename "$WATCH_DIR")"
    run_rclone copyto "$BACKUP_ARCHIVE" "$BACKUPREMOTEDIR/$(basename "$BACKUP_ARCHIVE")" --verbose
}

backup_remote_state() {
    [[ "$DO_BACKUP" != "yes" ]] && return
    TIMESTAMP=$(date '+%Y%m%d-%H%M%S')
    STAGING="$TMPPATH/remote-backup-$TIMESTAMP"
    BACKUP_ARCHIVE="$TMPPATH/remote-$TIMESTAMP.tar.gz"
    log "📦 Backing up remote $REMOTE_DIR to $BACKUP_ARCHIVE"
    if run_rclone copy "$REMOTE_DIR" "$STAGING" --verbose; then
        tar -czf "$BACKUP_ARCHIVE" -C "$TMPPATH" "remote-backup-$TIMESTAMP"
        run_rclone copyto "$BACKUP_ARCHIVE" "$BACKUPREMOTEDIR/$(basename "$BACKUP_ARCHIVE")" --verbose
        rm -rf "$STAGING" "$BACKUP_ARCHIVE"
    else
        log "❌ Remote backup failed"
    fi
}

check_remote_sync_flag() {
    local platform="$1" watchdir="$2" remotedir="$3" backup_remote_dir="$4"
    local norm_watchdir
    norm_watchdir=$(normalize_watchdir "$watchdir")
    local flag_path="GDBackup:sync-flags/${norm_watchdir}/${platform}.waiting"

    if run_rclone lsf "$flag_path" &>/dev/null; then
        log "🔄 Sync flag detected for $platform — syncing remote to local..."
        backup_local_state
        run_rclone sync "$remotedir" "$watchdir" --verbose
        chown -R "$USER" "$watchdir"
        find "$watchdir" -type f -exec chmod 644 {} +
        find "$watchdir" -type d -exec chmod 755 {} +
        run_rclone delete "$flag_path" --verbose
        log "✅ Remote-to-local sync complete, flag removed"
    fi
}

########## Watcher ##########
watch_folder() {
    local platform="$1" watch_dir="$2" remote_dir="$3" do_backup="$4" backup_remote_dir="$5"
    local norm_watchdir
    norm_watchdir=$(normalize_watchdir "$watch_dir")
    LOG="$LOG_DIR/folder-watcher-${norm_watchdir}.log"
    : > "$LOG"

    log "📂 DEBUG: Entered watch_folder with:"
    log "       platform=$platform"
    log "       watch_dir=$watch_dir"
    log "       remote_dir=$remote_dir"
    log "       do_backup=$do_backup"
    log "       backup_remote_dir=$backup_remote_dir"

    if [[ -z "$watch_dir" ]]; then
        log "❌ ERROR: watch_dir is empty!"
        return
    fi

    if [[ ! -d "$watch_dir" ]]; then
        log "❌ ERROR: watch_dir does not exist: $watch_dir"
        return
    fi

    log "👀 Watching $watch_dir ↔ $remote_dir"
    log "📂 DEBUG: Running inotifywait on $watch_dir"

    declare -A file_events
    declare moved_from=""
    local batch_timer_started=

    inotifywait -m -r -e create,modify,delete,move --format '%e %w%f' "$watch_dir" |
    while read -r event file; do
        relpath="${file#$watch_dir/}"

        case "$event" in
            CREATE*|MODIFY*) file_events["$relpath"]="copy" ;;
            DELETE*) file_events["$relpath"]="delete" ;;
            MOVED_FROM*) moved_from="$relpath" ;;
            MOVED_TO*)
                if [[ -n "$moved_from" ]]; then
                    file_events["$moved_from"]="moveto:$relpath"
                    moved_from=""
                else
                    file_events["$relpath"]="copy"
                fi
                ;;
        esac

        if [[ -z "$batch_timer_started" ]]; then
            batch_timer_started=true
            (
                sleep "$BATCH_INTERVAL"
                log "⏳ Processing batched events..."
                for f in "${!file_events[@]}"; do
                    action="${file_events[$f]}"
                    check_remote_sync_flag "$platform" "$watch_dir" "$remote_dir" "$backup_remote_dir"

                    case "$action" in
                        copy)
                            backup_remote_state
                            log "✏️ Uploading: $f"
                            run_rclone copyto "$watch_dir/$f" "$remote_dir/$f" --verbose --create-empty-src-dirs
                            run_rclone chmod "$remote_dir/$f" --files 777 --dirs 777 --verbose
                            chmod 644 "$watch_dir/$f"; chown "$USER" "$watch_dir/$f"
                            opposite_platform=$([[ "$platform" == "pc" ]] && echo "termux" || echo "pc")
                            flag_dir="GDBackup:sync-flags/$(normalize_watchdir "$watch_dir")"
                            run_rclone mkdir "$flag_dir"
                            echo "sync" | run_rclone rcat "$flag_dir/$opposite_platform.waiting"
                            ;;
                        delete)
                            log "🗑️ Deleting: $f"
                            run_rclone delete "$remote_dir/$f" --verbose
                            ;;
                        moveto:*)
                            newpath="${action#moveto:}"
                            log "🔀 Moving $f → $newpath"
                            run_rclone moveto "$remote_dir/$f" "$remote_dir/$newpath" --verbose
                            ;;
                    esac
                done

                find "$watch_dir" -type f -exec chmod 644 {} + -exec chown "$USER" {} +
                find "$watch_dir" -type d -exec chmod 755 {} + -exec chown "$USER" {} +

                unset file_events
                declare -A file_events
                batch_timer_started=
            ) &
        fi
    done
}

########## Main loop for all active folders ##########
jq -c '.folders[] | select(.active==true)' "$CONFIG_FILE" |
while IFS= read -r entry; do
    platform=$(jq -r .platform <<<"$entry")
    watch_dir=$(jq -r .watch_dir <<<"$entry")
    remote_dir=$(jq -r .remote_dir <<<"$entry")
    do_backup=$(jq -r .do_backup <<<"$entry")
    backup_remote_dir=$(jq -r .backup_remote_dir <<<"$entry")

    echo "🔍 DEBUG: platform=$platform"
    echo "🔍 DEBUG: watch_dir=$watch_dir"
    echo "🔍 DEBUG: remote_dir=$remote_dir"
    echo "🔍 DEBUG: do_backup=$do_backup"
    echo "🔍 DEBUG: backup_remote_dir=$backup_remote_dir"

    [[ -z "$watch_dir" ]] && echo "❌ ERROR: watch_dir is empty!" && continue
    [[ ! -d "$watch_dir" ]] && echo "❌ ERROR: watch_dir does not exist: $watch_dir" && continue

    watch_folder "$platform" "$watch_dir" "$remote_dir" "$do_backup" "$backup_remote_dir" &
done

wait
