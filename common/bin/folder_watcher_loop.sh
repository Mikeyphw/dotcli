#!/usr/bin/env zsh
set -eu

trap 'log "Script exiting with status $?."' EXIT

# ========== Config ==========
CONFIG_FILE="${CONFIG_FILE:-$HOME/.config/folder-watcher/config.json}"
TMPPATH="${TMPPATH:-/tmp}"
LOG_DIR="${LOG_DIR:-$TMPPATH/dir-watcher}"
mkdir -p "$LOG_DIR"

BATCH_INTERVAL="${BATCH_INTERVAL:-5}"  # seconds
USER="${USER:-$(whoami)}"

# ========== Helpers ==========
normalize_watchdir() { echo "$1" | tr '/' '_'; }

log() {
    local msg="[$(date '+%Y-%m-%d %H:%M:%S')] $*"
    print -r -- "$msg"
    if (( ${+LOG} )); then
        print -r -- "$msg" >> "$LOG"
    fi
}
log_debug() {
    log "DEBUG: $*"
    echo "DEBUG: $*" >&2
}

run_rclone() {
    log_debug "Running rclone with args: $*"
    rclone "$@" --config "$HOME/.config/rclone/rclone.conf"
}

backup_local_state() {
    local do_backup="$1"
    [[ "$do_backup" != "yes" ]] && return
    local timestamp backup_archive
    timestamp=$(date '+%Y%m%d-%H%M%S')
    backup_archive="$BACKUPDIR/${PLATFORM}-${timestamp}.tar.gz"
    mkdir -p "$BACKUPDIR"
    log "📦 Creating local backup: $backup_archive"
    tar -czf "$backup_archive" -C "$(dirname "$WATCH_DIR")" "$(basename "$WATCH_DIR")"
    run_rclone copyto "$backup_archive" "$BACKUPREMOTEDIR/$(basename "$backup_archive")" --verbose
}

backup_remote_state() {
    local do_backup="$1"
    [[ "$do_backup" != "yes" ]] && return
    local timestamp staging backup_archive
    timestamp=$(date '+%Y%m%d-%H%M%S')
    staging="$TMPPATH/remote-backup-$timestamp"
    backup_archive="$TMPPATH/remote-$timestamp.tar.gz"
    log "📦 Backing up remote $REMOTE_DIR to $backup_archive"
    if run_rclone copy "$REMOTE_DIR" "$staging" --verbose; then
        tar -czf "$backup_archive" -C "$TMPPATH" "remote-backup-$timestamp"
        run_rclone copyto "$backup_archive" "$BACKUPREMOTEDIR/$(basename "$backup_archive")" --verbose
        rm -rf "$staging" "$backup_archive"
    else
        log "❌ Remote backup failed"
    fi
}

check_remote_sync_flag() {
    local platform="$1" watchdir="$2" remotedir="$3" backup_remote_dir="$4" do_backup="$5"
    local norm_watchdir flag_path
    norm_watchdir=$(normalize_watchdir "$watchdir")
    flag_path="GDBackup:sync-flags/${norm_watchdir}/${platform}.waiting"

    if run_rclone lsf "$flag_path" &>/dev/null; then
        log "🔄 Sync flag detected for $platform — syncing remote to local..."
        backup_local_state "$do_backup"
        run_rclone sync "$remotedir" "$watchdir" --verbose
        chown -R "$USER" "$watchdir"
        find "$watchdir" -type f -exec chmod 644 {} +
        find "$watchdir" -type d -exec chmod 755 {} +
        run_rclone delete "$flag_path" --verbose
        log "✅ Remote-to-local sync complete, flag removed"
    fi
}

# ========== Watcher ==========
watch_folder() {
    local platform="$1" watch_dir="$2" remote_dir="$3" do_backup="$4" backup_remote_dir="$5" notify="$6"
    local norm_watchdir flag_dir flag_created=
    norm_watchdir=$(normalize_watchdir "$watch_dir")
    LOG="$LOG_DIR/folder-watcher-${norm_watchdir}.log"
    : > "$LOG"

    log_debug "Entered watch_folder for: $watch_dir"
    log_debug "Checking if directory exists: $watch_dir"

    if [[ -z "$watch_dir" || ! -d "$watch_dir" ]]; then
        log "❌ ERROR: Invalid watch_dir: $watch_dir"
        return 1
    fi

    log "👀 Watching $watch_dir ↔ $remote_dir"
    log_debug "Launching inotifywait"

    local -A file_events=()
    declare moved_from=""
    local batch_timer_started=

    # Uncomment for real usage:
     inotifywait -m -r -e create,modify,delete,move --format '%e %w%f' "$watch_dir" |
    #(while true; do echo "MODIFY $watch_dir/testfile"; sleep 2; done) |
    while read -r event file; do
        log_debug "Event received: $event on $file"

        local relpath="${file#$watch_dir/}"
        if [[ "$relpath" == "." || "$relpath" == "" ]]; then
            log_debug "Skipping event on root directory or empty path"
            continue
        fi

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
                flag_created=

                check_remote_sync_flag "$platform" "$watch_dir" "$remote_dir" "$backup_remote_dir" "$do_backup"

                for f in "${(@k)file_events}"; do
                    local action="${file_events[$f]}"
                    log_debug "Processing action=$action for file=$f"
                    case "$action" in
                        copy)
                            backup_remote_state "$do_backup"
                            log "✏️ Uploading: $f"
                            run_rclone copyto "$watch_dir/$f" "$remote_dir/$f" --verbose --create-empty-src-dirs
                            run_rclone chmod "$remote_dir/$f" --files 777 --dirs 777 --verbose
                            chmod 644 "$watch_dir/$f"; chown "$USER" "$watch_dir/$f"
                            ;;
                        delete)
                            log "🗑️ Deleting: $f"
                            run_rclone delete "$remote_dir/$f" --verbose
                            ;;
                        moveto:*)
                            local newpath="${action#moveto:}"
                            log "🔀 Moving $f → $newpath"
                            run_rclone moveto "$remote_dir/$f" "$remote_dir/$newpath" --verbose
                            ;;
                    esac

                    if [[ -z "$flag_created" && ( "$action" == "copy" || "$action" == "delete" || "$action" == moveto:* ) ]]; then
                        flag_dir="GDBackup:sync-flags/$norm_watchdir"
                        run_rclone mkdir "$flag_dir"
                        local opposite_platform=$([[ "$platform" == "pc" ]] && echo "termux" || echo "pc")
                        echo "sync" | run_rclone rcat "$flag_dir/$opposite_platform.waiting"
                        flag_created=1
                        log "🏳️ Sync flag created in $flag_dir for $opposite_platform"
                    fi
                done

                find "$watch_dir" -type f -exec chmod 644 {} + -exec chown "$USER" {} +
                find "$watch_dir" -type d -exec chmod 755 {} + -exec chown "$USER" {} +

                log_debug "Batch processing complete, resetting state"
                file_events=()
                batch_timer_started=
            ) &
        fi
    done
}

# ========== Main ==========
main() {
    log "Starting folder watcher loop"

    while true; do
        log_debug "Reading config file: $CONFIG_FILE"

        local active_folders
        active_folders=("${(@f)$(jq -c '.folders[] | select(.active==true)' "$CONFIG_FILE" 2>/dev/null || echo "")}")
        log_debug "Active folders count: ${#active_folders[@]}"

        if (( ${#active_folders[@]} == 0 )); then
            log "No active folders found in config. Sleeping $BATCH_INTERVAL seconds."
            sleep "$BATCH_INTERVAL"
            continue
        fi

        for folder_json in "${active_folders[@]}"; do
            local platform watch_dir remote_dir do_backup backup_remote_dir name

            platform=$(jq -r '.platform' <<< "$folder_json")
            watch_dir=$(jq -r '.watch_dir' <<< "$folder_json")
            remote_dir=$(jq -r '.remote_dir' <<< "$folder_json")
            do_backup=$(jq -r '.do_backup' <<< "$folder_json")
            backup_remote_dir=$(jq -r '.backup_remote_dir' <<< "$folder_json")
            name=$(jq -r '.name' <<< "$folder_json")

            log_debug "Launching watcher for platform=$platform, watch_dir=$watch_dir, remote_dir=$remote_dir"

            if [[ -z "$watch_dir" || ! -d "$watch_dir" ]]; then
                log "❌ Skipping invalid watch_dir: $watch_dir"
                continue
            fi

            (
                log_debug ">> Subshell starting for $watch_dir"
                watch_folder "$platform" "$watch_dir" "$remote_dir" "$do_backup" "$backup_remote_dir" "yes"
                local ec=$?
                log "👀 watch_folder exited with status $ec for $watch_dir"
                exit $ec
            ) &
            log_debug ">> Subshell launched for $watch_dir"
        done

        log_debug "Waiting for watchers to exit..."
        wait
        log "All folder watchers exited unexpectedly. Restarting in $BATCH_INTERVAL seconds..."
        sleep "$BATCH_INTERVAL"
    done
}

# ========== Run ==========
main
