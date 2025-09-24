#!/usr/bin/env zsh

# ─── Configurable Settings ──────────────────────────────────────────
DOTSYNC_NOTIFY=true
MAX_RUNS=2
MIN_INTERVAL_MINUTES=30
updated_flag="$MIKE_HOME/.dotfiles/.dotsync-updated"
tmp_flag="/tmp/.dotsync-last-run"
run_count_file="/tmp/.dotsync-run-count"

# ─── Time-Based Throttle ────────────────────────────────────────────
now_epoch=$(date +%s)
if [[ -f "$tmp_flag" ]]; then
    last_run_epoch=$(<"$tmp_flag")
    elapsed=$(( (now_epoch - last_run_epoch) / 60 ))
    if (( elapsed < MIN_INTERVAL_MINUTES )); then
        echo "⏱ Skipping dotsync: last run was $elapsed minutes ago (< $MIN_INTERVAL_MINUTES)."
        exit 0
    fi
fi
echo "$now_epoch" > "$tmp_flag"

# ─── Run Count Check ────────────────────────────────────────────────
if [[ -f "$run_count_file" ]]; then
    run_count=$(<"$run_count_file")
else
    run_count=0
fi

if (( run_count >= MAX_RUNS )); then
    echo "⚠️ dotsync has already run $run_count times this session. Showing status:"
    "$MIKE_HOME/.dotfiles/bin/dotsync" -X
    exit 0
fi

echo $((run_count + 1)) > "$run_count_file"

# ─── Sync Logic ─────────────────────────────────────────────────────
if ! "$MIKE_HOME/.dotfiles/bin/dotsync" -X >/dev/null 2>&1; then
    "$MIKE_HOME/.dotfiles/bin/dotsync" -U >/dev/null 2>&1 && \
    "$MIKE_HOME/.dotfiles/bin/dotsync" -L --verbose >/dev/null 2>&1

    touch "$updated_flag"

    if [[ "$DOTSYNC_NOTIFY" == "true" ]]; then
        command -v termux-toast >/dev/null && termux-toast "✔ Dotfiles updated. Reload shell?"
        command -v notify-send >/dev/null && notify-send "Dotfiles updated" "Reload shell to apply changes?"
    fi
fi
