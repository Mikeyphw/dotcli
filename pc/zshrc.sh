# ─── Environment Setup ──────────────────────────────────────────────
export DOTFILES="$HOME/.dotfiles"
export HOSTFOLDER=pc
export HOSTNAME=mike_550XDA
export ENV_PLATFORM="pc"
REPO="git@github.com:Mikeyphw/MyDotFiles.git"

# ─── PATH Setup ─────────────────────────────────────────────────────
path_add() { [[ ":$PATH:" != *":$1:"* ]] && export PATH="$1:$PATH"; }
path_add "$HOME/.local/bin"
path_add "$HOME/.cargo/bin"
path_add "$HOME/.local/bin/common"
path_add "$HOME/.local/bin/specific"
path_add "/home/linuxbrew/.linuxbrew/bin"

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
neofetch --ascii --source ~/.config/neofetch/alien.sh

# ─── Dotfiles Sync (Truly Silent Background) ────────────────────────
#( exec nohup zsh -c '
#  DOTSYNC_NOTIFY=true
#  updated_flag="$HOME/.dotfiles/.dotsync-updated"

#  if ! "$HOME/.dotfiles/bin/dotsync" -X >/dev/null 2>&1; then
#      "$HOME/.dotfiles/bin/dotsync" -U >/dev/null 2>&1 && \
#      "$HOME/.dotfiles/bin/dotsync" -L --verbose >/dev/null 2>&1
#
#      touch "$updated_flag"
#
#      if [[ "$DOTSYNC_NOTIFY" == "true" ]]; then
#          command -v termux-toast >/dev/null && termux-toast "✔ Dotfiles updated. Reload shell?"
#          command -v notify-send >/dev/null && notify-send "Dotfiles updated" "Reload shell to apply changes?"
#      fi
#  fi
#
#  if [[ -f "$updated_flag" ]]; then
#      rm -f "$updated_flag"
#      echo -e "\n\033[1;32m✔ Dotfiles updated.\033[0m"
#      source "$HOME/.zshrc"
#  fi
#' >/dev/null 2>&1 & )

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

theme_path=$(find "$HOME/.config/oh-my-posh/themes" -type f | grep -i "$OMPTHEME" | head -n 1)
[[ -n "$theme_path" ]] && eval "$(oh-my-posh init zsh --config "$theme_path")"

# ─── Tool Integrations (Turbo Mode) ─────────────────────────────────
zinit ice wait lucid blockf atload"{ [[ -f /home/mike/.config/broot/launcher/bash/br ]] && source /home/mike/.config/broot/launcher/bash/br }"
zinit snippet "$HOME/.config/dummy.zsh"

zinit ice wait lucid blockf atload"{ command -v zoxide >/dev/null && eval \"\$(zoxide init zsh)\" }"
zinit snippet "$HOME/.config/dummy.zsh"

zinit ice wait lucid blockf atload"{ command -v direnv >/dev/null && eval \"\$(direnv hook zsh)\" }"
zinit snippet "$HOME/.config/dummy.zsh"

# ─── Sourcing Custom Configs (Immediate) ────────────────────────────
source "$DOTFILES/pc/sourcing.sh"
[[ -f "$HOME/.zsh_plugins" ]] && source "$HOME/.zsh_plugins"

# ─── Dotfiles Sync on Exit ──────────────────────────────────────────
on_exit_sync() {
  if command -v "$DOTFILES/bin/dotsync" >/dev/null; then
    if ! tmux has-session -t dotsync_exit_hook 2>/dev/null; then
      tmux new-session -d -s dotsync_exit_hook " \
        {
          LOGFILE='$HOME/dotsync.log'; \
          echo \"[$(date '+%Y-%m-%d %H:%M:%S')] Starting dotsync hook\" >> \$LOGFILE; \
          echo \"User: \$(whoami), Host: \$(hostname), Shell: \$SHELL\" >> \$LOGFILE; \
          echo \"DOTFILES: $DOTFILES, HOSTFOLDER: $HOSTFOLDER\" >> \$LOGFILE; \
          '$DOTFILES/bin/dotsync' -P >> \$LOGFILE 2>&1; \
          echo \"dotsync exit code: \$?\" >> \$LOGFILE; \
          rsync --checksum '$HOME/.zshrc' '$DOTFILES/$HOSTFOLDER/zshrc.sh' >> \$LOGFILE 2>&1; \
          echo \"rsync exit code: \$?\" >> \$LOGFILE; \
          echo \"[$(date '+%Y-%m-%d %H:%M:%S')] Hook complete\" >> \$LOGFILE; \
          tail -n 500 \$LOGFILE > \$LOGFILE.tmp && mv \$LOGFILE.tmp \$LOGFILE; \
        }; tmux kill-session -t dotsync_exit_hook"
    fi
  fi
}
autoload -Uz add-zsh-hook
add-zsh-hook zshexit on_exit_sync

