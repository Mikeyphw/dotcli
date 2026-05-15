# Legacy transition-only host zshrc snapshot. Keep new shell behavior in
# dotclirc.yaml, zsh_plugins.yaml, and sourced fragments instead.
# ───  Environment Variables ───────────────────────────────────────
export HOME="/home/mike"
export DOTFILES="$HOME/.dotfiles"
export HOSTFOLDER="pc"
export HOSTNAME="mike_550XDA"
export REPO="git@github.com:Mikeyphw/MyDotFiles.git"
export DOTSYNC_MIN_LOGIN_INTERVAL_MINUTES=30
export DOTSYNC_EXIT_GRACE_MINUTES=10
export DOTSYNC_MAX_RUNS_PER_SESSION=100000
export GEM_HOME="$HOME/.gem"
export PATH="$GEM_HOME/bin:$PATH"
export RIPGREP_CONFIG_PATH="$HOME/.ripgreprc"
export PYTHONPATH=$HOME/.local/lib/python3.14/site-packages:$PYTHONPATH

ZSH_AUTOSUGGEST_STRATEGY='match_prev_cmd'
ZSH_AUTOSUGGEST_USE_ASYNC=true
alias dotsync="$DOTFILES/bin/dotsync"
#alias python3=/home/linuxbrew/.linuxbrew/bin/python3
#alias python=python3
#alias pip3=/home/linuxbrew/.linuxbrew/bin/pip3
#alias pip=pip3
# ───  Dotfiles Initialization ─────────────────────────────────────
if [[ ! -d "$DOTFILES" ]]; then
  git clone "$REPO" "$DOTFILES" >/dev/null 2>&1 && source "$HOME/.zshrc" || exit 1
fi

# ─── PATH Setup ───────────────────────────────────────────────────
path_add() { [[ ":$PATH:" != *":$1:"* ]] && export PATH="$1:$PATH"; }

path_add "$HOME/.local/bin"
path_add "$HOME/.cargo/bin"
path_add "$HOME/.local/bin/common"
path_add "$HOME/.local/bin/specific"
path_add "/home/linuxbrew/.linuxbrew/bin"
export PATH="$PATH:$HOME/.rvm/bin"  # RVM should be last
fpath=(~/.completions/common $fpath)
fpath=(~/.completions/specific $fpath)

( exec nohup zsh -c '
  "$DOTFILES/common/bin/dtf_check_and_run.zsh" >/dev/null 2>&1

  if [[ -f "$HOME/.dotsync-updated" ]]; then
    rm -f "$HOME/.dotsync-updated"
    echo -e "\n[1;32m✔ Dotfiles updated.\033[0m"
    source "$HOME/.zshrc"
  fi
' >/dev/null 2>&1 & )

# ───  Zinit Setup & Plugins ───────────────────────────────────────
ZINIT_HOME="$HOME/.local/share/zinit/zinit.git"

if [[ ! -f "$ZINIT_HOME/zinit.zsh" ]]; then
  echo "Installing Zinit..."
  mkdir -p "$ZINIT_HOME" && chmod g-rwX "$ZINIT_HOME"
  git clone https://github.com/zdharma-continuum/zinit "$ZINIT_HOME" || echo "Zinit clone failed"
fi

autoload -Uz _zinit
(( ${+_comps} )) && _comps[zinit]=_zinit

touch "$HOME/.config/dummy.zsh"

# Core annexes
for plugin in \
  zdharma-continuum/zinit-annex-as-monitor \
  zdharma-continuum/zinit-annex-bin-gem-node \
  zdharma-continuum/zinit-annex-patch-dl \
  zdharma-continuum/zinit-annex-rust; do
  zinit ice wait lucid blockf
  zinit light "$plugin"
done

# Tool integrations
zinit ice wait lucid blockf atload"{ [[ -f $HOME/.config/broot/launcher/bash/br ]] && source $HOME/.config/broot/launcher/bash/br }"
zinit snippet "$HOME/.config/dummy.zsh"

zinit ice wait lucid blockf atload"{ command -v zoxide >/dev/null && smartcache eval zoxide init zsh }"
zinit snippet "$HOME/.config/dummy.zsh"

zinit ice wait lucid blockf atload"{ command -v direnv >/dev/null && smartcache eval direnv hook zsh }"
zinit snippet "$HOME/.config/dummy.zsh"


# ───  Homebrew Environment ────────────────────────────────────────
if command -v brew >/dev/null; then
  smartcache eval "$(brew --prefix)/bin/brew shellenv" > /dev/null 2>&1
fi

# ───  PyEnv Environment ────────────────────────────────────────
export PYENV_ROOT="$HOME/.pyenv"
export PATH="$HOME/.pyenv/bin:$PATH"

# Initialize pyenv for Zsh
eval "$(pyenv init -)"

# Initialize pyenv-virtualenv for Zsh (if you have the virtualenv plugin)
eval "$(pyenv virtualenv-init -)"

#pyenv activate zsh_env > /dev/null 2>&1
pyenv global 3.14.0

# ─── Sourcing Custom Configs ────────────────────────────────────────
source "$DOTFILES/$HOSTFOLDER/sourcing.sh"

# ─── Visual Greeting ─────────────────────────────────────────────
neofetch --ascii --source "$HOME/.config/neofetch/alien.sh"

# ───
smartcache eval oh-my-posh init zsh --config "$HOME/.config/oh-my-posh/themes/catppuccin_frappe.omp.json"
autoload -Uz compinit
compinit
export PATH="$HOME/.rbenv/bin:$PATH"
smartcache eval rbenv init - zsh > /dev/null 2>&1

# >>> dotcli zsh >>>
[[ -r "$HOME/.config/dotcli/generated/zsh/zshrc" ]] && source "$HOME/.config/dotcli/generated/zsh/zshrc"
# <<< dotcli zsh <<<
