# Host-specific shell state preserved from the previous handwritten ~/.zshrc.

export REPO="${REPO:-git@github.com:Mikeyphw/MyDotFiles.git}"
export PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-/opt/playwright-browsers}"
export ZIP2GIT_REPO="${ZIP2GIT_REPO:-$HOME/Documents/Projects/Mike_SVMods}"
export SVMODS="${SVMODS:-/media/mike/HomeII/Games/gog/stardew-valley/game/Mods}"

alias rclone-move-mp4='$HOME/.local/bin/rclone move --include "*.mp4" --timeout 10m --contimeout 2m --low-level-retries 10 --retries 10 --retries-sleep 30s --transfers 1 --checkers 2 --bwlimit 5M --tpslimit 2 --ignore-existing --log-file=rclone.log --log-level=DEBUG --progress'
