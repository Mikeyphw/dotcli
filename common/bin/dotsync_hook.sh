#!/bin/zsh

# Grace period in minutes (default: 0)
GRACE_MINUTES="${1:-10}"
GRACE_SECONDS=$((GRACE_MINUTES * 60))

LOGFILE="$HOME/dotsync.log"
TIMESTAMP_FILE="$HOME/.dotsync_last_run"

# Get current time and last run time
NOW=$(date +%s)
LAST_RUN=0
[[ -f "$TIMESTAMP_FILE" ]] && LAST_RUN=$(cat "$TIMESTAMP_FILE")

# Check if enough time has passed
if (( NOW - LAST_RUN < GRACE_SECONDS )); then
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] Skipping dotsync: grace period not met" >> "$LOGFILE"
  exit 0
fi

# Proceed with sync
{
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] Starting dotsync hook"
  echo "User: $(whoami), Host: $(hostname), Shell: $SHELL"
  echo "DOTFILES: $DOTFILES, HOSTFOLDER: $HOSTFOLDER"
  rsync --checksum "$HOME/.zshrc" "$DOTFILES/$HOSTFOLDER/zshrc.sh"
  echo "rsync exit code: $?"
  "$DOTFILES/bin/dotsync" -P
  echo "dotsync exit code: $?"
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] Hook complete"
  tail -n 500 "$LOGFILE" > "$LOGFILE.tmp" && mv "$LOGFILE.tmp" "$LOGFILE"
} >> "$LOGFILE" 2>&1

# Update timestamp
echo "$NOW" > "$TIMESTAMP_FILE"

# Kill tmux session
tmux kill-session -t dotsync_exit_hook

