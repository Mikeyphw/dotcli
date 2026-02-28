# ~/.zshrc

[[ -o interactive ]] || return 0

#ZSHRC_DEBUG=1
_zlog() { [[ -n "${ZSHRC_DEBUG:-}" ]] && print -r -- "[zshrc] $*"; }
_zlog "start"

# ─── Environment Variables ───────────────────────────────────────
: "${EDITOR:=micro}"
: "${DOTCLI:=$HOME/.local/share/dotcli}"
: "${DOTFILES:=$DOTCLI/dotfiles}"
: "${HOSTFOLDER:=pc}"
: "${HOSTNAME:=mike_550XDA}"
: "${REPO:=git@github.com:Mikeyphw/MyDotFiles.git}"

export EDITOR DOTCLI DOTFILES HOSTFOLDER REPO

export DOTSYNC_MIN_LOGIN_INTERVAL_MINUTES=30
export DOTSYNC_EXIT_GRACE_MINUTES=10
export DOTSYNC_MAX_RUNS_PER_SESSION=100000

export GEM_HOME="${GEM_HOME:-$HOME/.gem}"
export RIPGREP_CONFIG_PATH="$HOME/.ripgreprc"
export HOMEBREW_BUILD_FROM_SOURCE=0
export HOMEBREW_NO_ENV_HINTS=1
export DOTNET_CLI_TELEMETRY_OPTOUT=1
export SVMODS="/media/mike/HomeII/Games/gog/stardew-valley/game/Mods"
export PLAYWRIGHT_BROWSERS_PATH="/opt/playwright-browsers"
export ZIP2GIT_REPO="/home/mike/Documents/Projects/Mike_SVMods"

zlong_send_notifications=false
zlong_duration=2
zlong_ignore_cmds="vim ssh pacman yay svtool ls yazi"

ZSH_AUTOSUGGEST_STRATEGY='match_prev_cmd'
ZSH_AUTOSUGGEST_USE_ASYNC=true

alias rclone-move-mp4='$HOME/.local/bin/rclone move --include "*.mp4" --timeout 10m --contimeout 2m --low-level-retries 10 --retries 10 --retries-sleep 30s --transfers 1 --checkers 2 --bwlimit 5M --tpslimit 2 --ignore-existing --log-file=rclone.log --log-level=DEBUG --progress'

# ─── Oh My Posh Theme Selector ───────────────────────────────────
: "${OMP_THEMES_DIR:=$HOME/.local/share/omp-themes}"
: "${OMP_THEME:=craver.sweetdracula-ui.omp.json}" # basename only
export OMP_THEMES_DIR OMP_THEME

# ─── PATH / FPATH Setup (deduped) ────────────────────────────────
typeset -U path fpath

path_add() { [[ -d "$1" ]] && path=("$1" "${path[@]}"); }
fpath_prepend() { [[ -d "$1" ]] && fpath=("$1" "${fpath[@]}"); }

path_add "$GEM_HOME/bin"
path_add "$HOME/.local/bin"
path_add "$HOME/.local/bin/common"
path_add "$HOME/.local/bin/specific"
path_add "$HOME/.cargo/bin"
path_add "$HOME/.dotnet"
path_add "$HOME/.dotnet/tools"
path_add "$HOME/.rbenv/bin"
path_add "${PYTHONUSERBASE:-$HOME/.local}/bin"
[[ -d "$HOME/.rvm/bin" ]] && path+=("$HOME/.rvm/bin")

# Custom completion dirs should win (prepend)
fpath_prepend "$HOME/.completions/common"
fpath_prepend "$HOME/.completions/specific"

# ─── Export Module Paths ─────────────────────────────────────────
export_modules() {
  emulate -L zsh
  setopt localoptions nullglob

  local base_dir="$HOME/.python_scripts/modules"
  local small_dir="$base_dir/small-modules"
  local dir bn var_name

  [[ -d "$base_dir" ]] || return 0

  for dir in "$base_dir"/*/; do
    bn="${dir:t}"
    [[ "$bn" == "small-modules" ]] && continue
    var_name="${${bn//-/_}:u}"
    export "MODULE_${var_name}=$dir"
  done

  [[ -d "$small_dir" ]] || return 0
  for dir in "$small_dir"/*/; do
    bn="${dir:t}"
    var_name="${${bn//-/_}:u}"
    export "MODULE_${var_name}=$dir"
  done
}
export_modules

# ─── Smartcache Wrapper (FIXED) ──────────────────────────────────
smart_eval() {
  emulate -L zsh
  setopt localoptions

  local code
  if command -v smartcache >/dev/null 2>&1; then
    code="$(smartcache eval -- "$@" 2>/dev/null)" || return $?
  else
    code="$("$@" 2>/dev/null)" || return $?
  fi
  [[ -n "$code" ]] && eval "$code"
}

# ─── Homebrew Environment (conditional) ──────────────────────────
if [[ -d "/home/linuxbrew/.linuxbrew" ]]; then
  export HOMEBREW_PREFIX="/home/linuxbrew/.linuxbrew"
  export HOMEBREW_CELLAR="/home/linuxbrew/.linuxbrew/Cellar"
  export HOMEBREW_REPOSITORY="/home/linuxbrew/.linuxbrew/Homebrew"

  # Ensure brew site-functions are visible before compinit
  fpath_prepend "/home/linuxbrew/.linuxbrew/share/zsh/site-functions"

  path_add "/home/linuxbrew/.linuxbrew/bin"
  path_add "/home/linuxbrew/.linuxbrew/sbin"

  [[ -z "${MANPATH-}" ]] || export MANPATH=":${MANPATH#:}"
  export INFOPATH="/home/linuxbrew/.linuxbrew/share/info:${INFOPATH:-}"
fi

# ─── Zinit Setup (non-fatal) ─────────────────────────────────────
ZINIT_HOME="${ZINIT_HOME:-$HOME/.local/share/zinit/zinit.git}"
if [[ -f "$ZINIT_HOME/zinit.zsh" ]]; then
  source "$ZINIT_HOME/zinit.zsh"
  _zlog "zinit sourced"
else
  _zlog "zinit missing, trying clone"
  mkdir -p "$ZINIT_HOME" 2>/dev/null
  if command -v git >/dev/null 2>&1; then
    command git clone https://github.com/zdharma-continuum/zinit "$ZINIT_HOME" >/dev/null 2>&1 || \
      print -u2 -- "[zshrc] WARN: zinit clone failed (continuing without zinit)"
    [[ -f "$ZINIT_HOME/zinit.zsh" ]] && source "$ZINIT_HOME/zinit.zsh"
  else
    print -u2 -- "[zshrc] WARN: git not found (continuing without zinit)"
  fi
fi

# ─── Zinit annexes + plugins file ────────────────────────────────
if (( $+functions[zinit] )); then
  zinit wait"0" lucid blockf for \
    zdharma-continuum/zinit-annex-as-monitor \
    zdharma-continuum/zinit-annex-bin-gem-node \
    zdharma-continuum/zinit-annex-patch-dl \
    zdharma-continuum/zinit-annex-rust

  [[ -f "$HOME/.zsh_plugins" ]] && source "$HOME/.zsh_plugins"
  _zlog "plugins file sourced"
else
  _zlog "zinit unavailable; skipped plugins"
fi

# ─── Sourcing Custom Configs ─────────────────────────────────────
if [[ -f "$DOTFILES/${HOSTNAME:-}/sourcing.sh" ]]; then
  source "$DOTFILES/${HOSTNAME}/sourcing.sh"
  _zlog "host sourcing.sh sourced"
fi

# ─── Completions (robust) ────────────────────────────────────────
setopt COMPLETE_ALIASES
zmodload zsh/complist 2>/dev/null || true

autoload -Uz compinit

ZSH_CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/zsh"
mkdir -p "$ZSH_CACHE_DIR" 2>/dev/null
ZSH_COMPDUMP="${ZSH_CACHE_DIR}/zcompdump-${ZSH_VERSION}"

if (( $+functions[zinit] )) && (( $+functions[zicompinit] )); then
  zicompinit -d "$ZSH_COMPDUMP" >/dev/null 2>&1 || zicompinit -i -d "$ZSH_COMPDUMP" >/dev/null 2>&1
  (( $+functions[zicdreplay] )) && zicdreplay -q
else
  compinit -d "$ZSH_COMPDUMP" >/dev/null 2>&1 || compinit -i -d "$ZSH_COMPDUMP" >/dev/null 2>&1
fi

# Register zinit completion AFTER compinit (_comps exists now)
if (( $+functions[zinit] )); then
  autoload -Uz _zinit
  compdef _zinit zinit
fi

# Completion UX defaults (safe, plays well with fzf-tab)
zstyle ':completion:*' menu select
zstyle ':completion:*' matcher-list 'm:{a-zA-Z}={A-Za-z}'
zstyle ':completion:*' completer _expand _complete _correct _approximate
zstyle ':completion:*' use-cache on
zstyle ':completion:*' cache-path "$ZSH_CACHE_DIR/compcache"

_zlog "compinit done"

# ─── Prompt / Tool Inits (conditional) ───────────────────────────
if command -v pyenv >/dev/null 2>&1; then
  export PYENV_ROOT="$HOME/.pyenv"
  [[ -d "$PYENV_ROOT/bin" ]] && path_add "$PYENV_ROOT/bin"
  smart_eval pyenv init -
  smart_eval pyenv virtualenv-init -
  _zlog "pyenv init"
fi

if command -v rbenv >/dev/null 2>&1; then
  smart_eval rbenv init - zsh
  _zlog "rbenv init"
fi

if command -v zoxide >/dev/null 2>&1; then
  smart_eval zoxide init zsh
  _zlog "zoxide init"
fi

if command -v atuin >/dev/null 2>&1; then
  smart_eval atuin init zsh
  _zlog "atuin init"
fi

if command -v oh-my-posh >/dev/null 2>&1; then
  omp_cfg="$OMP_THEMES_DIR/$OMP_THEME"
  if [[ -f "$omp_cfg" ]]; then
    smart_eval oh-my-posh init zsh --config "$omp_cfg"
  else
    print -u2 -- "[zshrc] WARN: OMP theme not found: $omp_cfg"
    smart_eval oh-my-posh init zsh --config "$HOME/.config/oh-my-posh/themes/peru_dracula.omp.json"
  fi
  unset omp_cfg
  _zlog "oh-my-posh init"
fi

# ─── FZF Defaults ────────────────────────────────────────────────
export FZF_DEFAULT_OPTS="$FZF_DEFAULT_OPTS \
  --color=fg:#F8F8F2,bg:#161925,hl:#BD93F9 \
  --color=fg+:#F8F8F2,bg+:#232634,hl+:#8BE9FD \
  --color=info:#FFB86C,prompt:#FF79C6,spinner:#BD93F9 \
  --color=pointer:#FF5555,marker:#50FA7B,header:#6272A4 \
  --color=border:#44475A,gutter:-1 \
  --height=40% --layout=reverse --border"

alias linuxbrew-python3="/home/linuxbrew/.linuxbrew/bin/python3"
alias linuxbrew-pip3="/home/linuxbrew/.linuxbrew/bin/pip3"

# ─── Completion Doctor (manual) ──────────────────────────────────
zcomp-doctor() {
  emulate -L zsh
  print -r -- "ZSH_VERSION=$ZSH_VERSION"
  print -r -- "fpath[1..5]=${(j:,:)fpath[1,5]}"
  print -r -- "compinit dump: $ZSH_COMPDUMP"
  command -v compaudit >/dev/null 2>&1 && compaudit | sed -n '1,20p'
  print -r -- "Try: rm -f ${ZSH_CACHE_DIR}/zcompdump-* && exec zsh"
}

# ─── Visual Greeting ─────────────────────────────────────────────
if [[ "${TERM_PROGRAM:-}" != "vscode" ]] && command -v fastfetch >/dev/null 2>&1; then
  fastfetch
  _zlog "fastfetch ran"
fi

zstyle ':completion:diff2git:*' use-fzf yes
zstyle ':completion:diff2git:*' fzf-multi yes

_zlog "end"
