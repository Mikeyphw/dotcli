export HISTFILE="$HOME/.zsh_history"

# Number of commands to keep in memory and file
export HISTSIZE=10000
export SAVEHIST=10000

# History behavior options
setopt INC_APPEND_HISTORY       # Append to history file immediately
setopt SHARE_HISTORY            # Share history across sessions
setopt HIST_IGNORE_DUPS         # Ignore duplicate commands
setopt HIST_REDUCE_BLANKS       # Remove superfluous blanks
setopt HIST_IGNORE_ALL_DUPS

# Load zkbd keymap if available
autoload -U zkbd
zkbd_file="${ZDOTDIR:-$HOME}/.zkbd/$TERM-${DISPLAY:-$VENDOR-$OSTYPE}"
[[ -f "$zkbd_file" ]] && source "$zkbd_file"

# Bind keys using zkbd-detected sequences
[[ -n "${key[Home]}"       ]] && bindkey "${key[Home]}" beginning-of-line
[[ -n "${key[End]}"        ]] && bindkey "${key[End]}" end-of-line
[[ -n "${key[Insert]}"     ]] && bindkey "${key[Insert]}" overwrite-mode
[[ -n "${key[Delete]}"     ]] && bindkey "${key[Delete]}" delete-char
(( ${+widgets[history-substring-search-up]} )) && bindkey '^[[1;2A' history-substring-search-up
(( ${+widgets[history-substring-search-down]} )) && bindkey '^[[1;2B' history-substring-search-down
[[ -n "${key[Left]}"       ]] && bindkey "${key[Left]}" backward-char
[[ -n "${key[Right]}"      ]] && bindkey "${key[Right]}" forward-char
[[ -n "${key[Backspace]}"  ]] && bindkey "${key[Backspace]}" backward-delete-char

# Modifier-aware keys (fallback for Ctrl/Shift + arrows)
bindkey '^[[1;5D' backward-word       # Ctrl + ←
bindkey '^[[1;5C' forward-word        # Ctrl + →
bindkey '^[[1;2D' backward-char       # Shift + ←
bindkey '^[[1;2C' forward-char        # Shift + →

# Essential Zsh keybinds
bindkey '^A' beginning-of-line        # Ctrl+A
bindkey '^E' end-of-line              # Ctrl+E
bindkey '^U' kill-whole-line          # Ctrl+U
bindkey '^K' kill-line                # Ctrl+K
bindkey '^W' backward-kill-word       # Ctrl+W
bindkey '^Y' yank                     # Ctrl+Y
bindkey '^T' transpose-chars          # Ctrl+T
bindkey '^_' undo                     # Ctrl+_
bindkey '^R' history-incremental-search-backward  # Ctrl+R
bindkey '^P' up-line-or-history       # Ctrl+P
bindkey '^N' down-line-or-history     # Ctrl+N
bindkey '^[.' insert-last-word        # Alt+.
bindkey '^[b' backward-word           # Alt+B
bindkey '^[f' forward-word            # Alt+F
bindkey '^L' clear-screen             # Ctrl+L
bindkey '^G' send-break               # Ctrl+G
bindkey '^D' delete-char-or-list      # Ctrl+D
