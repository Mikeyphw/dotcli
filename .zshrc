export DOTFILES="$HOME/.dotfiles"
export HOSTFOLDER=pc
export HOSTNAME=mike_550XDA
REPO="git@github.com:Mikeyphw/MyDotFiles.git"

run_build_and_sync() {
  BUILD_OUTPUT=$("$DOTFILES/bin/build.py" 2>/dev/null)

  if ! echo "$BUILD_OUTPUT" | grep -q "No changes detected. Nothing to do."; then
    "$DOTFILES/bin/dotsync_v2" -L clean >/dev/null 2>&1
    source "$HOME/.zshrc"
  fi
}

# Clone if missing
if [[ ! -d "$DOTFILES" ]]; then
  git clone "$REPO" "$DOTFILES" >/dev/null 2>&1 || exit 1
  run_build_and_sync
else
  # Update remote only if FETCH_HEAD is stale or missing
  if [[ ! -f "$DOTFILES/.git/FETCH_HEAD" || "$(find "$DOTFILES/.git/FETCH_HEAD" -mmin +5 2>/dev/null)" ]]; then
    git -C "$DOTFILES" remote update >/dev/null 2>&1
  fi

  LOCAL=$(git -C "$DOTFILES" rev-parse @)
  REMOTE=$(git -C "$DOTFILES" rev-parse @{u})

  if [[ "$LOCAL" != "$REMOTE" ]]; then
    git -C "$DOTFILES" pull --ff-only >/dev/null 2>&1
    run_build_and_sync

    if command -v termux-notification >/dev/null 2>&1; then
      termux-notification --title "Dotfiles Updated" --content "Your dotfiles repo has been pulled."
    elif command -v notify-send >/dev/null 2>&1; then
      notify-send "Dotfiles Updated" "Your dotfiles repo has been pulled."
    fi
  else
    run_build_and_sync
  fi
fi

source "$DOTFILES/pc/zshrc.sh"

