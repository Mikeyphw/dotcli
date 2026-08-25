# Shared shell environment for the generated dotcli zsh flow.

: "${EDITOR:=micro}"
export EDITOR

export GEM_HOME="${GEM_HOME:-$HOME/.gem}"
export RIPGREP_CONFIG_PATH="${RIPGREP_CONFIG_PATH:-$HOME/.ripgreprc}"
export HOMEBREW_BUILD_FROM_SOURCE="${HOMEBREW_BUILD_FROM_SOURCE:-0}"
export HOMEBREW_NO_ENV_HINTS="${HOMEBREW_NO_ENV_HINTS:-1}"
export DOTNET_CLI_TELEMETRY_OPTOUT="${DOTNET_CLI_TELEMETRY_OPTOUT:-1}"
export OMP_THEMES_DIR="${OMP_THEMES_DIR:-$HOME/.config/oh-my-posh/themes}"
export OMP_THEME="${OMP_THEME:-catppuccin_mocha.omp.json}"

zlong_send_notifications="${zlong_send_notifications:-false}"
zlong_duration="${zlong_duration:-2}"
zlong_ignore_cmds="${zlong_ignore_cmds:-vim ssh pacman yay svtool ls yazi}"

ZSH_AUTOSUGGEST_STRATEGY="${ZSH_AUTOSUGGEST_STRATEGY:-match_prev_cmd}"
ZSH_AUTOSUGGEST_USE_ASYNC="${ZSH_AUTOSUGGEST_USE_ASYNC:-true}"

path_add() {
  [[ -d "$1" ]] || return 0
  path=("${(@)path:#$1}")
  path=("$1" "${path[@]}")
}

fpath_prepend() {
  [[ -d "$1" ]] || return 0
  fpath=("${(@)fpath:#$1}")
  fpath=("$1" "${fpath[@]}")
}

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

export_modules

if [[ -d "/home/linuxbrew/.linuxbrew" ]]; then
  export HOMEBREW_PREFIX="/home/linuxbrew/.linuxbrew"
  export HOMEBREW_CELLAR="/home/linuxbrew/.linuxbrew/Cellar"
  export HOMEBREW_REPOSITORY="/home/linuxbrew/.linuxbrew/Homebrew"

  fpath_prepend "/home/linuxbrew/.linuxbrew/share/zsh/site-functions"
  path_add "/home/linuxbrew/.linuxbrew/bin"
  path_add "/home/linuxbrew/.linuxbrew/sbin"

  [[ -z "${MANPATH-}" ]] || export MANPATH=":${MANPATH#:}"
  export INFOPATH="/home/linuxbrew/.linuxbrew/share/info:${INFOPATH:-}"
fi
