
DOTFILES="$HOME/.dotfiles"
REPO="git@github.com:Mikeyphw/MyDotFiles.git"
export HOSTNAME=termux

if [[ ! -d "$DOTFILES" ]]; then
  echo "Cloning dotfiles into $DOTFILES..."
  git clone "$REPO" "$DOTFILES" || exit 1
  cd "$DOTFILES" || exit 1
  "$DOTFILES/build_dotsyncrc.sh" && "$DOTFILES/common/bin/dotsync" -L clean
  source "$HOME/.zshrc"
else
  cd "$DOTFILES" || exit 1
  git remote update > /dev/null 2>&1
  LOCAL=$(git rev-parse @)
  REMOTE=$(git rev-parse @{u})
  BASE=$(git merge-base @ @{u})

  if [[ "$LOCAL" != "$REMOTE" ]]; then
    git pull --ff-only
    "$DOTFILES/build_dotsyncrc.sh" && "$DOTFILES/common/bin/dotsync" -L clean
    source "$HOME/.zshrc"

    # Notify based on environment
    if command -v termux-notification >/dev/null 2>&1; then
      termux-notification --title "Dotfiles Updated" --content "Your dotfiles repo has been pulled."
    elif command -v notify-send >/dev/null 2>&1; then
      notify-send "Dotfiles Updated" "Your dotfiles repo has been pulled."
    fi
  fi
fi

cd $HOME
source $DOTFILES/$HOSTNAME/zshrc.sh
