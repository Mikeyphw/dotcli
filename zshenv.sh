autoload -Uz compinit
compinit

# History file location
export HISTFILE="$HOME/.zsh_history"

# Number of commands to keep in memory and file
export HISTSIZE=10000
export SAVEHIST=10000

# History behavior options
setopt INC_APPEND_HISTORY       # Append to history file immediately
setopt SHARE_HISTORY            # Share history across sessions
setopt HIST_IGNORE_DUPS         # Ignore duplicate commands
setopt HIST_REDUCE_BLANKS       # Remove superfluous blanks
bindkey '^[[A' history-substring-search-up
bindkey '^[[B' history-substring-search-down
bindkey '^[[1;5D' backward-word       # Ctrl+←
bindkey '^[[1;5C' forward-word        # Ctrl+→
bindkey '^[[1;2D' backward-char       # Shift+←
bindkey '^[[1;2C' forward-char        # Shift+→

# Ensure _HOME is set
[[ -z "$_HOME" ]] && _HOME="$HOME"

# Function to source files in a directory
source_files_in_dir() {
  local dir="$1"
  local files=()
  local exports=""
  local aliases=""
  local autostart=""
  local coreutils_aliases="$dir/coreutils-aliases"
  local cargo_bin="$HOME/.cargo/bin"

  for file in "$dir"/{.,}*(.N); do
    [[ "$file" == *.txt || "$file" == *.off || "${file:t}" == .zsh_plugins* ]] && continue

    case "${file:t}" in
      exports) exports="$file" ;;
      aliases) aliases="$file" ;;
      autostart) autostart="$file" ;;
      coreutils-aliases) continue ;;  # Handle separately
      *) files+=("$file") ;;
    esac
  done

  # Source regular files first
  for file in "${files[@]}"; do
    source "$file"
  done

  # Conditionally source autostart
  if [[ "$ENV_PLATAFORM" == "termux" ]]; then
    if [[ "$(whoami)" == "root" ]]; then
      local root_autostart="$_HOME/mobile-root/autostart"
      [[ -f "$root_autostart" ]] && source "$root_autostart"
    else
      [[ -n "$autostart" && -f "$autostart" ]] && source "$autostart"
    fi
  else
    [[ -n "$autostart" && -f "$autostart" ]] && source "$autostart"
  fi

  # Source coreutils-aliases only if Rust coreutils are present
  if [[ -x "$cargo_bin/ls" || -x "$cargo_bin/coreutils" ]]; then
    [[ -f "$coreutils_aliases" ]] && source "$coreutils_aliases"
  fi

  # Source exports first, then aliases
  [[ -f "$exports" ]] && source "$exports"
  [[ -f "$aliases" ]] && source "$aliases"
}

# Source platform-specific environment directories
local env_dir="$_HOME/.zsh-env/$ENV_PLATAFORM"
local common_dir="$_HOME/.zsh-env/common/"
local mycli_installer="$common_dir/mycli/mycli_installer.zsh"

[[ -d "$common_dir" ]] && source_files_in_dir "$common_dir"
[[ -d "$env_dir" ]] && source_files_in_dir "$env_dir"


fpath=($HOME/.zsh-env/common/completions $fpath)
autoload -Uz compinit && compinit
