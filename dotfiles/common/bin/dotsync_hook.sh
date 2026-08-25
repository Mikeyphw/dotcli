#!/usr/bin/env zsh

# Legacy transition helper. The supported steady-state workflow is manual
# `dotcli rsync` / `dotcli git`, not shell-exit syncing.

# Grace period in minutes (default: 10)
GRACE_MINUTES=10
FORCE_RUN=false

# Parse arguments
for arg in "$@"; do
  case "$arg" in
    --force)
      FORCE_RUN=true
      ;;
    [0-9]*)
      GRACE_MINUTES="$arg"
      ;;
  esac
done

GRACE_SECONDS=$((GRACE_MINUTES * 60))
LOGFILE="$HOME/dotsync.log"
TIMESTAMP_FILE="$HOME/.dotsync_last_run"

# Get current time and last run time
NOW=$(date +%s)
LAST_RUN=0
[[ -f "$TIMESTAMP_FILE" ]] && LAST_RUN=$(cat "$TIMESTAMP_FILE")

# Check grace period unless forced
if ! $FORCE_RUN && (( NOW - LAST_RUN < GRACE_SECONDS )); then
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
