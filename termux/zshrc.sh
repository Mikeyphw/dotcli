# ─── Environment Setup ──────────────────────────────────────────────
export DOTFILES="$HOME/.dotfiles"
export HOSTFOLDER=termux
export HOSTNAME=termux
export ENV_PLATFORM="termux"
REPO="git@github.com:Mikeyphw/MyDotFiles.git"

# ─── PATH Setup ─────────────────────────────────────────────────────
path_add() { [[ ":$PATH:" != *":$1:"* ]] && export PATH="$1:$PATH"; }
path_add "$HOME/.local/bin"
path_add "$HOME/.cargo/bin"
path_add "$HOME/.local/bin/common"
path_add "$HOME/.local/bin/specific"
path_add "/home/linuxbrew/.linuxbrew/bin"
path_add "$DOTFILES/bin"

# ─── Homebrew Setup ────────────────────────────────────────────────
if command -v brew >/dev/null; then
  eval "$($(brew --prefix)/bin/brew shellenv)"
fi

# ─── Dotfiles Repo ──────────────────────────────────────────────────
if [[ ! -d "$DOTFILES" ]]; then
  git clone "$REPO" "$DOTFILES" >/dev/null 2>&1 && source "$HOME/.zshrc" || exit 1
fi

# ─── Zinit Setup ────────────────────────────────────────────────────
ZINIT_HOME="$HOME/.local/share/zinit/zinit.git"
if [[ ! -f "$ZINIT_HOME/zinit.zsh" ]]; then
  echo "Installing Zinit..."
  mkdir -p "$ZINIT_HOME" && chmod g-rwX "$ZINIT_HOME"
  git clone https://github.com/zdharma-continuum/zinit "$ZINIT_HOME" || echo "Zinit clone failed"
fi

source "$ZINIT_HOME/zinit.zsh"
autoload -Uz _zinit
(( ${+_comps} )) && _comps[zinit]=_zinit

# ─── Visual Greeting ────────────────────────────────────────────────
$DOTFILES/termux/bin/alien.sh
#neofetch --ascii --source ~/.config/neofetch/alien.sh

# ─── Dotfiles Sync (Truly Silent Background) ────────────────────────
( exec nohup zsh -c '
  DOTSYNC_NOTIFY=true
  updated_flag="$HOME/.dotfiles/.dotsync-updated"
  repo="$HOME/.dotfiles"

  cd "$repo"

  # Check for unstaged or uncommitted changes
  if [[ -n "$(git status --porcelain)" ]]; then
      echo "⚠️ You have uncommitted changes in your dotfiles repo."
      echo "Please commit them before syncing."
      exit 1
  fi

  # Push changes if any
  if [[ -n "$(git log origin/HEAD..HEAD)" ]]; then
      git push origin HEAD >/dev/null 2>&1 && \
      "$repo/bin/dotsync" -L --verbose >/dev/null 2>&1

      touch "$updated_flag"

      if [[ "$DOTSYNC_NOTIFY" == "true" ]]; then
          command -v termux-toast >/dev/null && termux-toast "✔ Dotfiles pushed & synced. Reload shell?"
          command -v notify-send >/dev/null && notify-send "Dotfiles synced" "Reload shell to apply changes?"
      fi
  fi

  if [[ -f "$updated_flag" ]]; then
      rm -f "$updated_flag"
      echo -e "\n\033[1;32m✔ Dotfiles updated.\033[0m"
      source "$HOME/.zshrc"
  fi
' >/dev/null 2>&1 & )
# ─── Zinit Plugin Loading (Turbo Mode) ──────────────────────────────
touch "$HOME/.config/dummy.zsh"

zinit ice wait lucid blockf
zinit snippet "$HOME/.config/dummy.zsh"

zinit ice wait lucid blockf
zinit light zdharma-continuum/zinit-annex-as-monitor

zinit ice wait lucid blockf
zinit light zdharma-continuum/zinit-annex-bin-gem-node

zinit ice wait lucid blockf
zinit light zdharma-continuum/zinit-annex-patch-dl

zinit ice wait lucid blockf
zinit light zdharma-continuum/zinit-annex-rust

# ─── Prompt Setup (Foreground) ──────────────────────────────────────
export OMPTHEME=sonicboom_dark

[[ -f ~/.fzf.zsh ]] && source ~/.fzf.zsh

#theme_path=$(find "$HOME/.config/oh-my-posh/themes" -type f | grep -i "$OMPTHEME" | head -n 1)
#[[ -n "$theme_path" ]] && eval "$(oh-my-posh init zsh --config "$theme_path")"
eval $(starship init zsh)
# ─── Tool Integrations (Turbo Mode) ─────────────────────────────────
zinit ice wait lucid blockf atload"{ [[ -f /home/mike/.config/broot/launcher/bash/br ]] && source /home/mike/.config/broot/launcher/bash/br }"
zinit snippet "$HOME/.config/dummy.zsh"

zinit ice wait lucid blockf atload"{ command -v zoxide >/dev/null && eval \"\$(zoxide init zsh)\" }"
zinit snippet "$HOME/.config/dummy.zsh"

zinit ice wait lucid blockf atload"{ command -v direnv >/dev/null && eval \"\$(direnv hook zsh)\" }"
zinit snippet "$HOME/.config/dummy.zsh"

# ─── Sourcing Custom Configs (Immediate) ────────────────────────────
source "$DOTFILES/termux/sourcing.sh"
[[ -f "$HOME/.zsh_plugins" ]] && source "$HOME/.zsh_plugins"

fpath+=("$HOME/.zsh-plugins/safe-rm-zsh")
autoload -Uz compinit && compinit
alias rms="$HOME/.zsh-plugins/safe-rm-zsh/safe-rm.zsh"
#eval "$(starship init zsh)"

smartcache eval /data/data/com.termux/files/usr/bin/oh-my-posh init zsh --config "/data/data/com.termux/files/home/.config/oh-my-posh/themes/agnoster.minimal.omp.json"
smartcache eval oh-my-posh init zsh --config "/data/data/com.termux/files/home/.config/oh-my-posh/themes/multiverse-neon.omp.json"
