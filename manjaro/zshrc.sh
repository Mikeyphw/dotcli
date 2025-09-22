# ─── Environment Setup ──────────────────────────────────────────────
export MIKE_HOME="$HOME"
export DOTFILES="$MIKE_HOME/.dotfiles"
export HOSTFOLDER="manjaro"
export HOSTNAME="manjaro"
REPO="git@github.com:Mikeyphw/MyDotFiles.git"
ZSH_AUTOSUGGEST_STRATEGY="match_prev_cmd"
ZSH_AUTOSUGGEST_USE_ASYNC=true

alias dotsync="$DOTFILES/bin/dotsync"

# ─── PATH Setup ─────────────────────────────────────────────────────
path_add() { [[ ":$PATH:" != *":$1:"* ]] && export PATH="$1:$PATH"; }
path_add "$MIKE_HOME/.local/bin"
path_add "$MIKE_HOME/.cargo/bin"
path_add "$MIKE_HOME/.local/bin/common"
path_add "$MIKE_HOME/.local/bin/specific"
[[ -d "/home/linuxbrew/.linuxbrew/bin" ]] && path_add "/home/linuxbrew/.linuxbrew/bin"

# ─── Dotfiles Repo ──────────────────────────────────────────────────
if [[ ! -d "$DOTFILES" ]]; then
  if command -v git >/dev/null; then
    git clone "$REPO" "$DOTFILES" >/dev/null 2>&1 && \
    [[ -f "$MIKE_HOME/.zshrc" ]] && source "$MIKE_HOME/.zshrc"
  else
    echo "❌ Git not found. Cannot clone dotfiles."
    exit 1
  fi
fi

# ─── Zinit Setup ────────────────────────────────────────────────────
ZINIT_HOME="$MIKE_HOME/.local/share/zinit/zinit.git"
if [[ ! -f "$ZINIT_HOME/zinit.zsh" ]]; then
  echo "Installing Zinit..."
  mkdir -p "$ZINIT_HOME" && chmod g-rwX "$ZINIT_HOME"
  command -v git >/dev/null && \
  git clone https://github.com/zdharma-continuum/zinit "$ZINIT_HOME" || echo "Zinit clone failed"
fi

[[ -f "$ZINIT_HOME/zinit.zsh" ]] && source "$ZINIT_HOME/zinit.zsh"
autoload -Uz _zinit
(( ${+_comps} )) && _comps[zinit]=_zinit

# ─── Zinit Plugin Loading ───────────────────────────────────────────
touch "$MIKE_HOME/.config/dummy.zsh"

zinit ice wait lucid blockf
zinit snippet "$MIKE_HOME/.config/dummy.zsh"

zinit ice wait lucid blockf
zinit light zdharma-continuum/zinit-annex-as-monitor
zinit light zdharma-continuum/zinit-annex-bin-gem-node
zinit light zdharma-continuum/zinit-annex-patch-dl
zinit light zdharma-continuum/zinit-annex-rust

# ─── Tool Integrations ──────────────────────────────────────────────
[[ -f "$MIKE_HOME/.config/broot/launcher/bash/br" ]] && \
  zinit ice wait lucid blockf atload"{ source $MIKE_HOME/.config/broot/launcher/bash/br }" && \
  zinit snippet "$MIKE_HOME/.config/dummy.zsh"

command -v zoxide >/dev/null && \
  zinit ice wait lucid blockf atload"{ smartcache eval zoxide init zsh }" && \
  zinit snippet "$MIKE_HOME/.config/dummy.zsh"

command -v direnv >/dev/null && \
  zinit ice wait lucid blockf atload"{ smartcache eval direnv hook zsh }" && \
  zinit snippet "$MIKE_HOME/.config/dummy.zsh"

[[ -f "$MIKE_HOME/.zsh_plugins" ]] && source "$MIKE_HOME/.zsh_plugins"

# ─── Visual Greeting ────────────────────────────────────────────────
command -v neofetch >/dev/null && \
  [[ -f "$MIKE_HOME/.config/neofetch/alien.sh" ]] && \
  neofetch --ascii --source "$MIKE_HOME/.config/neofetch/alien.sh"

# ─── Dotfiles Sync (Background) ─────────────────────────────────────
( exec nohup zsh -c '
  DOTSYNC_NOTIFY=true
  updated_flag="$DOTFILES/.dotsync-updated"

  if command -v "$DOTFILES/bin/dotsync" >/dev/null && \
     ! "$DOTFILES/bin/dotsync" -X >/dev/null 2>&1; then

      "$DOTFILES/bin/dotsync" -U >/dev/null 2>&1 && \
      "$DOTFILES/bin/dotsync" -L --verbose >/dev/null 2>&1

      touch "$updated_flag"

      if [[ "$DOTSYNC_NOTIFY" == "true" ]]; then
          command -v notify-send >/dev/null && \
          notify-send "Dotfiles updated" "Reload shell to apply changes?"
      fi
  fi

  if [[ -f "$updated_flag" ]]; then
      rm -f "$updated_flag"
      echo -e "\n\033[1;32m✔ Dotfiles updated.\033[0m"
      [[ -f "$MIKE_HOME/.zshrc" ]] && source "$MIKE_HOME/.zshrc"
  fi
' >/dev/null 2>&1 & )

# ─── Homebrew Setup (Optional) ──────────────────────────────────────
command -v brew >/dev/null && \
  smartcache eval "$(brew --prefix)/bin/brew shellenv" >/dev/null 2>&1

# ─── Prompt Setup ───────────────────────────────────────────────────
[[ -f "$MIKE_HOME/.fzf.zsh" ]] && source "$MIKE_HOME/.fzf.zsh"

command -v oh-my-posh >/dev/null && \
  smartcache eval oh-my-posh init zsh --config "$MIKE_HOME/.config/oh-my-posh/themes/space.omp.json" >/dev/null 2>&1

# ─── Sourcing Custom Configs ────────────────────────────────────────
[[ -f "$DOTFILES/$HOSTFOLDER/sourcing.sh" ]] && source "$DOTFILES/$HOSTFOLDER/sourcing.sh"

# ─── Dotfiles Sync on Exit ──────────────────────────────────────────
on_exit_sync() {
  if command -v "$DOTFILES/bin/dotsync" >/dev/null; then
    if command -v tmux >/dev/null && ! tmux has-session -t dotsync_exit_hook 2>/dev/null; then
      tmux new-session -d -s dotsync_exit_hook "$MIKE_HOME/.local/bin/dotsync_hook.sh"
    fi
  fi
}
autoload -Uz add-zsh-hook
add-zsh-hook zshexit on_exit_sync

zstyle ':completion:*' matcher-list 'm:{a-z}={A-Z}'

# ─── Atuin Setup ────────────────────────────────────────────────────
[[ -f "$MIKE_HOME/.atuin/bin/env" ]] && source "$MIKE_HOME/.atuin/bin/env"
command -v atuin >/dev/null && smartcache eval atuin init zsh

# ─── Completion Setup ───────────────────────────────────────────────
fpath=($MIKE_HOME/.completions/common $MIKE_HOME/.completions/specific $fpath)
autoload -Uz compinit
compinit

