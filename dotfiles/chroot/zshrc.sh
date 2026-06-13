# Legacy transition-only host zshrc snapshot. Keep new shell behavior in
# dotclirc.yaml, zsh_plugins.yaml, and sourced fragments instead.
# ─── Environment Setup ──────────────────────────────────────────────
export MIKE_HOME="/home/mike"
export DOTFILES="$MIKE_HOME/.dotfiles"
export HOSTFOLDER=chroot-env
export HOSTNAME=mike_550XDA
export ENV_PLATFORM="chroot-env"
REPO="git@github.com:Mikeyphw/MyDotFiles.git"
ZSH_AUTOSUGGEST_STRATEGY=match_prev_cmd
ZSH_AUTOSUGGEST_USE_ASYNC=true
alias dotsync="$MIKE_HOME/.dotfiles/bin/dotsync"
# ─── PATH Setup ─────────────────────────────────────────────────────
path_add() { [[ ":$PATH:" != *":$1:"* ]] && export PATH="$1:$PATH"; }
path_add "$MIKE_HOME/.local/bin"
path_add "$MIKE_HOME/.cargo/bin"
path_add "$MIKE_HOME/.local/bin/common"
path_add "$MIKE_HOME/.local/bin/specific"
path_add "/home/linuxbrew/.linuxbrew/bin"

# ─── Dotfiles Repo ──────────────────────────────────────────────────
if [[ ! -d "$DOTFILES" ]]; then
  git clone "$REPO" "$DOTFILES" >/dev/null 2>&1 && source "$MIKE_HOME/.zshrc" || exit 1
fi

# ─── Zinit Setup ────────────────────────────────────────────────────
ZINIT_HOME="$MIKE_HOME/.local/share/zinit/zinit.git"
if [[ ! -f "$ZINIT_HOME/zinit.zsh" ]]; then
  echo "Installing Zinit..."
  mkdir -p "$ZINIT_HOME" && chmod g-rwX "$ZINIT_HOME"
  git clone https://github.com/zdharma-continuum/zinit "$ZINIT_HOME" || echo "Zinit clone failed"
fi

autoload -Uz _zinit
(( ${+_comps} )) && _comps[zinit]=_zinit

# ─── Zinit Plugin Loading (Turbo Mode) ──────────────────────────────
touch "$MIKE_HOME/.config/dummy.zsh"

zinit ice wait lucid blockf
zinit snippet "$MIKE_HOME/.config/dummy.zsh"

zinit ice wait lucid blockf
zinit light zdharma-continuum/zinit-annex-as-monitor

zinit ice wait lucid blockf
zinit light zdharma-continuum/zinit-annex-bin-gem-node

zinit ice wait lucid blockf
zinit light zdharma-continuum/zinit-annex-patch-dl

zinit ice wait lucid blockf
zinit light zdharma-continuum/zinit-annex-rust

# ─── Tool Integrations (Turbo Mode) ─────────────────────────────────
zinit ice wait lucid blockf atload"{ [[ -f /home/mike/.config/broot/launcher/bash/br ]] && source /home/mike/.config/broot/launcher/bash/br }"
zinit snippet "$MIKE_HOME/.config/dummy.zsh"

zinit ice wait lucid blockf atload"{ command -v zoxide >/dev/null && smartcache eval zoxide init zsh }"
zinit snippet "$MIKE_HOME/.config/dummy.zsh"

zinit ice wait lucid blockf atload"{ command -v direnv >/dev/null && smartcache eval direnv hook zsh }"
zinit snippet "$MIKE_HOME/.config/dummy.zsh"

[[ -f "$MIKE_HOME/.zsh_plugins" ]] && source "$MIKE_HOME/.zsh_plugins"

# ─── Visual Greeting ────────────────────────────────────────────────
neofetch
#--ascii --source ~/.config/neofetch/alien.sh

# ─── Dotfiles Sync (Truly Silent Background) ────────────────────────
( exec nohup zsh -c '
  DOTSYNC_NOTIFY=true
  updated_flag="$MIKE_HOME/.dotfiles/.dotsync-updated"

  if ! "$MIKE_HOME/.dotfiles/bin/dotsync" -X >/dev/null 2>&1; then
      "$MIKE_HOME/.dotfiles/bin/dotsync" -U >/dev/null 2>&1 && \
      "$MIKE_HOME/.dotfiles/bin/dotsync" -L --verbose >/dev/null 2>&1

      touch "$updated_flag"

      if [[ "$DOTSYNC_NOTIFY" == "true" ]]; then
          command -v termux-toast >/dev/null && termux-toast "✔ Dotfiles updated. Reload shell?"
          command -v notify-send >/dev/null && notify-send "Dotfiles updated" "Reload shell to apply changes?"
      fi
  fi

  if [[ -f "$updated_flag" ]]; then
      rm -f "$updated_flag"
      echo -e "\n\033[1;32m✔ Dotfiles updated.\033[0m"
      source "$MIKE_HOME/.zshrc"
  fi
' >/dev/null 2>&1 & )


# ─── Homebrew Setup ────────────────────────────────────────────────
if command -v brew >/dev/null; then
  smartcache eval $(brew --prefix)/bin/brew shellenv > /dev/null 2>&1
fi

# ─── Prompt Setup (Foreground) ──────────────────────────────────────
[[ -f ~/.fzf.zsh ]] && source ~/.fzf.zsh

omp_cfg="${OMP_THEMES_DIR:-$HOME/.config/oh-my-posh/themes}/$OMP_THEME"
if [[ -f "$omp_cfg" ]]; then
  smartcache eval oh-my-posh init zsh --config "$omp_cfg" > /dev/null 2>&1
fi
unset omp_cfg


# ─── Sourcing Custom Configs (Immediate) ────────────────────────────
source "$DOTFILES/chroot/sourcing.sh"

# ─── Dotfiles Sync on Exit ──────────────────────────────────────────
on_exit_sync() {
  if command -v "$DOTFILES/bin/dotsync" >/dev/null; then
    if ! tmux has-session -t dotsync_exit_hook 2>/dev/null; then
      tmux new-session -d -s dotsync_exit_hook "~/.local/bin/dotsync_hook.sh"
    fi
  fi
}
autoload -Uz add-zsh-hook
add-zsh-hook zshexit on_exit_sync

zstyle ':completion:*' matcher-list 'm:{a-z}={A-Z}'

. "$MIKE_HOME/.atuin/bin/env"

smartcache eval atuin init zsh
# Add custom completion directories to fpath
fpath=($HOME/.completions/common $HOME/.completions/specific $fpath)

# Reinitialize completion system
autoload -Uz compinit
compinit

# >>> dotcli zsh >>>
[[ -r "$HOME/.config/dotcli/generated/zsh/zshrc" ]] && source "$HOME/.config/dotcli/generated/zsh/zshrc"
# <<< dotcli zsh <<<
