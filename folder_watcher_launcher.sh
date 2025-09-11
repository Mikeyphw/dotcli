#!/usr/bin/env bash
export CONFIG_FILE="/data/data/com.termux/files/home/.config/folder-watcher/config.json"
export TMPPATH="${TMPDIR:-/tmp}"
export USER="$(whoami)"
export BATCH_INTERVAL=5
export LOG_DIR="$TMPPATH/dir-watcher"
mkdir -p "$LOG_DIR"
bash "/data/data/com.termux/files/home/.local/bin/folder_watcher_loop.sh"
