#!/usr/bin/env zsh
set -eu

# ========== Config ==========
CONFIG_FILE="${CONFIG_FILE:-$HOME/.config/folder-watcher/config.json}"
BATCH_INTERVAL="${BATCH_INTERVAL:-5}"  # seconds
DOTFILES="${DOTFILES:-$HOME/.dotfiles}"
PLATFORM="${PLATFORM:-$(uname -a | grep -qi android && echo termux || echo pc)}"
TMPDIR="${TMPDIR:-/tmp}"
LOG_DIR="${LOG_DIR:-$TMPDIR/dir-watcher}"
mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/folder-watcher-${PLATFORM}.log"
: > "$LOG"

# Remote targets
PC_IP="192.168.15.15"
PC_PORT=22
TERMUX_IP="192.168.15.20"
TERMUX_PORT=8022

# ========== Ignore Patterns ==========
WATCHIGNORE_FILE="$DOTFILES/.watchignore"
WATCHIGNORE_PATTERNS=()

if [[ -f "$WATCHIGNORE_FILE" ]]; then
    while IFS= read -r line; do
        [[ -z "$line" || "$line" =~ ^# ]] && continue
        [[ "$line" == */ ]] && line="${line}*"
        WATCHIGNORE_PATTERNS+=("$line")
    done < "$WATCHIGNORE_FILE"
fi

# ========== Helpers ==========
log() {
    local msg="[$(date '+%Y-%m-%d %H:%M:%S')] $*"
    echo "$msg"
    print -r -- "$msg" >> "$LOG"
}

notify_user() {
    local msg="$1"
    if [[ "$PLATFORM" == "termux" ]]; then
        termux-notification --title "Folder Watcher" --content "$msg" --priority high
        termux-toast "$msg"
        termux-vibrate -d 150
    else
        notify-send "Folder Watcher" "$msg"
    fi
}

sync_git_repo() {
    log "🔍 Checking for local changes before syncing..."

    if ! git -C "$DOTFILES" diff --quiet || ! git -C "$DOTFILES" diff --cached --quiet; then
        log "⚠️ Local changes detected — stashing before sync"
        if ! git -C "$DOTFILES" stash push -m "Auto-stash before sync"; then
            log "❌ Failed to stash changes — aborting sync"
            notify_user "Git stash failed — manual fix needed"
            return 1
        fi
        stash_applied=true
    fi

    git -C "$DOTFILES" fetch --quiet
    local local_head remote_head
    local_head=$(git -C "$DOTFILES" rev-parse HEAD)
    remote_head=$(git -C "$DOTFILES" rev-parse origin/master)

    if [[ "$local_head" != "$remote_head" ]]; then
        log "🔄 Remote changes detected — resetting local copy"
        git -C "$DOTFILES" reset --hard origin/master --quiet
        log "✅ Local copy updated to match origin/master"
    else
        log "ℹ️ Local copy already up to date"
    fi

    if [[ "${stash_applied:-}" == true ]]; then
        log "📦 Reapplying stashed changes..."
        if ! git -C "$DOTFILES" stash pop; then
            log "❌ Conflict occurred during stash pop — manual resolution required"
            notify_user "Conflict during stash pop — fix manually"
            return 1
        fi
        log "✅ Stash reapplied successfully"
    fi
}

push_to_remote_repo() {
    local target_ip target_port
    if [[ "$PLATFORM" == "pc" ]]; then
        target_ip="$TERMUX_IP"
        target_port="$TERMUX_PORT"
    else
        target_ip="$PC_IP"
        target_port="$PC_PORT"
    fi

    log "📡 Syncing to remote $target_ip:$target_port via rsync..."
    if rsync -az --delete -e "ssh -p $target_port" "$DOTFILES/" "user@$target_ip:$DOTFILES/"; then
        log "✅ Rsync sync complete"
    else
        log "❌ Rsync sync failed"
        notify_user "Rsync to remote failed"

        if [[ "$target_ip" == "$TERMUX_IP" ]]; then
            log "🛠 Attempting to wake Termux and start sshd..."
            local TRIGGER_OUT="$TMPDIR/trigger.out"
            local trigger_pid

            timeout 3s "$HOME/.dotfiles/common/bin/send_command" "termux-wake-lock && sshd && exit 0" > "$TRIGGER_OUT" 2>/dev/null &
            trigger_pid=$!
            sleep 1

            if grep -q "Trigger sent" "$TRIGGER_OUT"; then
                log "🔁 Trigger sent — killing trigger process and retrying SSH connection..."
                kill "$trigger_pid" 2>/dev/null || true

                for i in {1..10}; do
                    sleep 1
                    if rsync -az --delete -e "ssh -p $target_port" "$DOTFILES/" "user@$target_ip:$DOTFILES/"; then
                        log "✅ Rsync sync successful after retry #$i"
                        break
                    fi
                    log "⏳ Retry #$i failed..."
                    [[ "$i" -eq 10 ]] && notify_user "Failed to reach Termux after retries"
                done
            else
                log "⚠️ Trigger command did not confirm — skipping retries"
                kill "$trigger_pid" 2>/dev/null || true
            fi
            rm -f "$TRIGGER_OUT"
        fi
    fi

    log "🚀 Running remote post-sync commands..."
    ssh -p "$target_port" "user@$target_ip" \
        '$HOME/.dotfiles/build_dotsyncrc.sh && $HOME/.dotfiles/common/bin/dotsync -L' && \
        log "✅ Remote post-sync commands executed" || \
        log "❌ Remote command execution failed"
}

# ========== Watcher ==========
watch_folder() {
    local dotsyncrc_changed=
    local -A file_events=()
    local batch_timer_started=

    log "👀 Watching $DOTFILES for changes..."

    inotifywait -m -r -e create,modify,delete,move \
        --exclude '(^|/)\.git(/|$)' \
        --exclude '.*\.swp$' \
        --exclude '.*~$' \
        --exclude '(^|/)\.DS_Store$' \
        --format '%e %w%f' "$DOTFILES" |
    while read -r event file; do
        local relpath="${file#$DOTFILES/}"

        for pattern in "${WATCHIGNORE_PATTERNS[@]}"; do
            if [[ "$relpath" == $pattern ]]; then
                log "🚫 Ignored: $relpath matches pattern '$pattern'"
                continue 2
            fi
        done

        log "📁 Event: $event on $file"

        [[ "$relpath" == ".dotsyncrc.toml" ]] && dotsyncrc_changed=1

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

                sync_git_repo

                git -C "$DOTFILES" add -A
                local commit_msg="Auto-sync: batch update $(date '+%Y-%m-%d %H:%M:%S')"

                if git -C "$DOTFILES" diff --cached --quiet; then
                    log "ℹ️ No changes to commit"
                else
                    git -C "$DOTFILES" commit -m "$commit_msg" --quiet
                    log "✅ Committed changes: $commit_msg"
                fi

                if [[ -z "$dotsyncrc_changed" ]]; then
                    if git -C "$DOTFILES" push --quiet; then
                        log "🚀 Pushed changes to remote"
                        notify_user "Changes pushed successfully"
                    else
                        log "❌ Git push failed"
                        notify_user "Git push failed"
                    fi
                else
                    log "⏸️ .dotsyncrc.toml changed, skipping push to wait for more changes"
                fi

                push_to_remote_repo

                log "✅ Batch processing complete"
                file_events=()
                batch_timer_started=
                dotsyncrc_changed=
            ) &
        fi
    done
}

# ========== Main ==========
main() {
    log "🚀 Starting folder watcher loop on $PLATFORM"

    while true; do
        watch_folder || {
            log "💥 Watcher crashed. Restarting in $BATCH_INTERVAL seconds..."
            notify_user "Folder watcher crashed — restarting"
            sleep "$BATCH_INTERVAL"
        }
    done
}

# ========== Run ==========
main
