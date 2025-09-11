#!/data/data/com.termux/files/usr/bin/bash

SESSION_NAME="zshwatch"

# Check if the session already exists
if ! tmux has-session -t "$SESSION_NAME" 2>/dev/null; then
  tmux new -d -s "$SESSION_NAME"\
  "env ENV_PLATAFORM=termux $HOME/.local/bin/zsh-folder-watcher.sh"
  echo "Started tmux session: $SESSION_NAME"
fi
