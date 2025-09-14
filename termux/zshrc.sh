source "$HOME/termux/sourcing.sh"
[[ ":$PATH:" != ":$HOME/.local/bin/common:" ]] && export PATH="$HOME/.local/bin/common:$PATH"
[[ -f "$HOME/.local/bin/common" ]] && source "$HOME/.local/bin/common"
[[ -f "$HOME/.completions/common" ]] && source "$HOME/.completions/common"
[[ -f "$HOME/.zsh_plugins" ]] && source "$HOME/.zsh_plugins"
[[ -f "$HOME/.common-env/mycli" ]] && source "$HOME/.common-env/mycli"
[[ -f "$HOME/.zsh.env" ]] && source "$HOME/.zsh.env"
[[ -f "$HOME/.common-env/aliases.sh" ]] && source "$HOME/.common-env/aliases.sh"
[[ -f "$HOME/.common-env/exports.sh" ]] && source "$HOME/.common-env/exports.sh"
[[ -f "$HOME/.common-env/functions.sh" ]] && source "$HOME/.common-env/functions.sh"
[[ -f "$HOME/None" ]] && source "$HOME/None"
[[ -f "$HOME/None" ]] && source "$HOME/None"
[[ -f "$HOME/.local/bin/specific" ]] && source "$HOME/.local/bin/specific"
[[ -f "$HOME/.completions/specific" ]] && source "$HOME/.completions/specific"
[[ -f "$HOME/.aliases" ]] && source "$HOME/.aliases"
[[ -f "$HOME/.autostart" ]] && source "$HOME/.autostart"
[[ -f "$HOME/.exports" ]] && source "$HOME/.exports"
[[ -f "$HOME/None" ]] && source "$HOME/None"
[[ ":$PATH:" != ":$HOME/.local/bin/common:" ]] && export PATH="$HOME/.local/bin/common:$PATH"
[[ ":$PATH:" != ":$HOME/.local/bin/common:" ]] && export PATH="$HOME/.local/bin/common:$PATH"
[[ ":$PATH:" != ":$HOME/.local/bin/common:" ]] && export PATH="$HOME/.local/bin/common:$PATH"
[[ ":$PATH:" != ":$HOME/.local/bin/common:" ]] && export PATH="$HOME/.local/bin/common:$PATH"
[[ ":$PATH:" != ":$HOME/.local/bin/common:" ]] && export PATH="$HOME/.local/bin/common:$PATH"
[[ ":$PATH:" != *":$HOME/.local/bin/common:"* ]] && export PATH="$HOME/.local/bin/common:$PATH"


#[[ -f "$HOME/zsh.env" ]] && source "$HOME/zsh.env"
autoload -Uz compinit
compinit
# ─── Environment Setup ─────────────────────────────────────────────
export HOSTNAME=termux
#$HOME/.dotfiles/build_dotsyncrc.sh
export ENV_PLATAFORM="termux"
export _HOME="$HOME"
export TERM="xterm-256color"
export PATH="$PREFIX/bin:$HOME/.local/bin:$PATH"

# ─── Folder Watcher Configuration ──────────────────────────────────
WATCH_DIR="$HOME/.zsh-env"
REMOTE_DIR="GDBackup:zsh-env"
BACKUP_DIR="GDBackup:zsh-env-backups"

# ─── Tmux Session for Folder Watcher ───────────────────────────────
#$HOME/pc/tmux-watcher.sh

# ─── Source Shell Environment ──────────────────────────────────────
#source "$HOME/.zsh-env/zshenv.sh"

# ─── File Manager Icons ────────────────────────────────────────────
source "$HOME/.config/lf/icons"

# ─── Oh My Posh Theme ──────────────────────────────────────────────


# ─── Optional Startup Scripts ──────────────────────────────────────
# source "$ZSH/oh-my-zsh.sh"
# "$HOME/mount_tv.zsh" &

# ─── Start SSH Daemon ──────────────────────────────────────────────
command -v sshd >/dev/null && sshd

# ─── Broot Launcher ────────────────────────────────────────────────
source "$HOME/.config/broot/launcher/bash/br"

# ─── Zoxide Integration ────────────────────────────────────────────
source "$HOME/zoxide.zsh"

# ─── Quiet Launch of Topg (if available) ───────────────────────────
#command -v topg >/dev/null && topg --quiet

# ─── Completion Scripts ────────────────────────────────────────────
#source "/storage/emulated/0/Termux/zsh/launch-completion.zsh"

### Added by Zinit's installer
if [[ ! -f $HOME/.local/share/zinit/zinit.git/zinit.zsh ]]; then
    print -P "%F{33} %F{220}Installing %F{33}ZDHARMA-CONTINUUM%F{220} Initiative Plugin Manager (%F{33}zdharma-continuum/zinit%F{220})…%f"
    command mkdir -p "$HOME/.local/share/zinit" && command chmod g-rwX "$HOME/.local/share/zinit"
    command git clone https://github.com/zdharma-continuum/zinit "$HOME/.local/share/zinit/zinit.git" && \
        print -P "%F{33} %F{34}Installation successful.%f%b" || \
        print -P "%F{160} The clone has failed.%f%b"
fi

source "$HOME/.local/share/zinit/zinit.git/zinit.zsh"
autoload -Uz _zinit
(( ${+_comps} )) && _comps[zinit]=_zinit

# Load a few important annexes, without Turbo
# (this is currently required for annexes)
zinit light-mode for \
    zdharma-continuum/zinit-annex-as-monitor \
    zdharma-continuum/zinit-annex-bin-gem-node \
    zdharma-continuum/zinit-annex-patch-dl \
    zdharma-continuum/zinit-annex-rust

### End of Zinit's installer chunk
source $HOME/.zsh_plugins
 alias tre="erd"


export OMPTHEME="$HOME/.config/oh-my-posh/themes/space.omp.json"

  eval "$(oh-my-posh init zsh --config "$OMPTHEME")"

