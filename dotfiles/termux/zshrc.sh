# Legacy transition-only host zshrc snapshot. Keep new shell behavior in
# dotclirc.yaml, zsh_plugins.yaml, and sourced fragments instead.
# ─── Environment Variables ──────────────────────────────────────────
export DOTFILES="$HOME/.dotfiles"
export HOSTFOLDER=termux
export HOSTNAME=termux
REPO="git@github.com:Mikeyphw/MyDotFiles.git"
ZSH_AUTOSUGGEST_STRATEGY='match_prev_cmd'
ZSH_AUTOSUGGEST_USE_ASYNC=true
alias dotsync="$HOME/.dotfiles/bin/dotsync"

# ─── Dotfiles Repo Setup ────────────────────────────────────────────
if [[ ! -d "$DOTFILES" ]]; then
  git clone "$REPO" "$DOTFILES" >/dev/null 2>&1 && source "$HOME/.zshrc" || exit 1
fi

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
  smartcache eval "$($(brew --prefix)/bin/brew shellenv)"
fi

# ─── Zinit Setup ────────────────────────────────────────────────────
ZINIT_HOME="$HOME/.local/share/zinit/zinit.git"
if [[ ! -f "$ZINIT_HOME/zinit.zsh" ]]; then
  echo "Installing Zinit..."
  mkdir -p "$ZINIT_HOME" && chmod g-rwX "$ZINIT_HOME"
  git clone https://github.com/zdharma-continuum/zinit "$ZINIT_HOME" || echo "Zinit clone failed"
fi

autoload -Uz _zinit
(( ${+_comps} )) && _comps[zinit]=_zinit

smartcache eval oh-my-posh init zsh --config "/data/data/com.termux/files/home/.config/oh-my-posh/themes/multiverse-neon.omp.json" > /dev/null 2>&1

# ─── Zinit Plugin Loading ───────────────────────────────────────────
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

# ─── Visual Greeting (Masking Startup) ──────────────────────────────
$DOTFILES/termux/bin/alien.sh

# ─── Dotfiles Sync (Silent Background) ──────────────────────────────
( exec nohup zsh -c '
  "$DOTFILES/common/bin/dtf_check_and_run.zsh" >/dev/null 2>&1

  if [[ -f "$HOME/.dotsync-updated" ]]; then
      rm -f "$HOME/.dotsync-updated"
      echo -e "\n[1;32m✔ Dotfiles updated.[0m"
      source "$HOME/.zshrc"
  fi
' >/dev/null 2>&1 & )

# ─── Tool Integrations ──────────────────────────────────────────────
zinit ice wait lucid blockf atload"{ [[ -f $HOME/.config/broot/launcher/bash/br ]] && source $HOME/.config/broot/launcher/bash/br }"
zinit snippet "$HOME/.config/dummy.zsh"

zinit ice wait lucid blockf atload"{ command -v zoxide >/dev/null && smartcache eval zoxide init zsh }"
zinit snippet "$HOME/.config/dummy.zsh"

zinit ice wait lucid blockf atload"{ command -v direnv >/dev/null && smartcache eval direnv hook zsh }"
zinit snippet "$HOME/.config/dummy.zsh"

# ─── Sourcing Custom Configs ────────────────────────────────────────
source "$DOTFILES/termux/sourcing.sh"

fpath+=("$HOME/.zsh-plugins/safe-rm-zsh")
autoload -Uz compinit && compinit
alias rms="$HOME/.zsh-plugins/safe-rm-zsh/safe-rm.zsh"

source "$HOME/.asdf/asdf.sh"

autoload -Uz compinit
compinit

# >>> dotcli zsh >>>
[[ -r "$HOME/.config/dotcli/generated/zsh/zshrc" ]] && source "$HOME/.config/dotcli/generated/zsh/zshrc"
# <<< dotcli zsh <<<
