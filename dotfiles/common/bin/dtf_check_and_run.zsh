#!/usr/bin/env zsh
set -euo pipefail

# Legacy transition helper. The supported steady-state workflow is manual
# `dotcli rsync` / `dotcli git`, not login-triggered syncing.

# ─── Config ─────────────────────────────────────────────────────────
DOTFILES="$HOME/.dotfiles"
LOGFILE="$HOME/dotsync.log"
TIMESTAMP_FILE="$HOME/.dotsync_last_run"
UPDATED_FLAG="$HOME/.dotsync-updated"

# Time throttles (only set defaults if not provided in env)
: "${DOTSYNC_MIN_LOGIN_INTERVAL_MINUTES:=30}"
: "${DOTSYNC_EXIT_GRACE_MINUTES:=10}"
: "${DOTSYNC_MAX_RUNS_PER_SESSION:=2}"

# Temp files (session-based)
TMPBASE="${TMPDIR:-/tmp}"
tmp_flag="$TMPBASE/.dotsync-last-run"
run_count_file="$TMPBASE/.dotsync-run-count"

# ─── Helpers ────────────────────────────────────────────────────────
log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" >>"$LOGFILE"; }

trim_log() {
    tail -n 500 "$LOGFILE" > "$LOGFILE.tmp" && mv "$LOGFILE.tmp" "$LOGFILE"
}

update_timestamp() {
    date +%s > "$TIMESTAMP_FILE"
}

notify_msg() {
    local title="$1" body="$2"
    command -v termux-toast >/dev/null && termux-toast "$title $body"
    command -v notify-send >/dev/null && notify-send "$title" "$body"
}

notify_updated() {
    [[ -f "$UPDATED_FLAG" ]] || return
    notify_msg "✔ Dotfiles updated" "Reload shell to apply changes?"
}

run_dotsync() {
    log "Starting dotsync hook (User=$(whoami), Host=$(hostname))"
    HOSTFOLDER=${HOSTFOLDER:-pc}
    rsync --checksum "$HOME/.zshrc" "$DOTFILES/$HOSTFOLDER/zshrc.sh"
    log "rsync exit code: $?"

    "$DOTFILES/bin/dotsync" -P
    log "dotsync exit code: $?"

    trim_log
    update_timestamp
    log "Hook complete"
}

# ─── Mode Logic ─────────────────────────────────────────────────────
mode="login"
force_run=false
while [[ $# -gt 0 ]]; do
    case "$1" in
        --systemd) mode="systemd" ;;
        --exit) mode="exit_hook" ;;
        --login) mode="login" ;;
        --force) force_run=true ;;
        [0-9]*) DOTSYNC_EXIT_GRACE_MINUTES="$1" ;;
    esac
    shift
done

now=$(date +%s)

case "$mode" in
    systemd)
        run_dotsync
        ;;
    exit_hook)
        last_run=0
        [[ -f "$TIMESTAMP_FILE" ]] && last_run=$(<"$TIMESTAMP_FILE")
        grace=$((DOTSYNC_EXIT_GRACE_MINUTES * 60))

        if ! $force_run && (( now - last_run < grace )); then
            log "Skipping dotsync (grace ${DOTSYNC_EXIT_GRACE_MINUTES}m not met)"
            exit 0
        fi

        # Run inside a detached tmux session so it doesn’t block logout,
        # and auto-kill session after completion
        tmux new-session -d -s dotsync_exit_hook \
            "$0 --systemd; tmux kill-session -t dotsync_exit_hook"
        ;;
    login)
        # Time-based throttle
        if [[ -f "$tmp_flag" ]]; then
            last_run=$(<"$tmp_flag")
            elapsed=$(( (now - last_run) / 60 ))
            if (( elapsed < DOTSYNC_MIN_LOGIN_INTERVAL_MINUTES )); then
                echo "⏱ Skipping dotsync: last run $elapsed min ago (<$DOTSYNC_MIN_LOGIN_INTERVAL_MINUTES)."
                exit 0
            fi
        fi
        echo "$now" > "$tmp_flag"

        # Per-session run count
        run_count=0
        [[ -f "$run_count_file" ]] && run_count=$(<"$run_count_file")
        if (( run_count >= DOTSYNC_MAX_RUNS_PER_SESSION )); then
            msg="⚠️ dotsync has already run $run_count times this session."
            notify_msg "dotsync limit reached" "$msg"
            "$DOTFILES/bin/dotsync" -X
            exit 0
        fi
        echo $((run_count + 1)) > "$run_count_file"

        # Run only if -X says update needed
        if ! "$DOTFILES/bin/dotsync" -X >/dev/null 2>&1; then
            "$DOTFILES/bin/dotsync" -U >/dev/null 2>&1 && \
            "$DOTFILES/bin/dotsync" -L --verbose >/dev/null 2>&1
            touch "$UPDATED_FLAG"
            notify_updated
        fi
        ;;
esac
