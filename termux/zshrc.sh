[[ ":$PATH:" != *":$HOME/.local/bin/common:"* ]] && export PATH="$HOME/.local/bin/common:$PATH"
[[ -f "$HOME/.common-env/config.sh" ]] && source "$HOME/.common-env/config.sh"
[[ -f "$HOME/.common-env/d.exports.sh" ]] && source "$HOME/.common-env/d.exports.sh"
[[ -f "$HOME/d.exports.sh" ]] && source "$HOME/d.exports.sh"
[[ -f "$HOME/.common-env/d.aliases.sh" ]] && source "$HOME/.common-env/d.aliases.sh"
[[ -f "$HOME/d.aliases.sh" ]] && source "$HOME/d.aliases.sh"
[[ -f "$HOME/.common-env/d.functions.sh" ]] && source "$HOME/.common-env/d.functions.sh"
[[ -f "$HOME/d.autostart.sh" ]] && source "$HOME/d.autostart.sh"
[[ -f "$HOME/d.functions.sh" ]] && source "$HOME/d.functions.sh"
[[ -f "$HOME/.common-env/config.sh" ]] && source "$HOME/.common-env/config.sh"
[[ -f "$HOME/.common-env/d.exports.sh" ]] && source "$HOME/.common-env/d.exports.sh"
[[ -f "$HOME/d.exports.sh" ]] && source "$HOME/d.exports.sh"
[[ -f "$HOME/.common-env/d.aliases.sh" ]] && source "$HOME/.common-env/d.aliases.sh"
[[ -f "$HOME/d.aliases.sh" ]] && source "$HOME/d.aliases.sh"
[[ -f "$HOME/.common-env/d.functions.sh" ]] && source "$HOME/.common-env/d.functions.sh"
[[ -f "$HOME/d.autostart.sh" ]] && source "$HOME/d.autostart.sh"
[[ -f "$HOME/d.functions.sh" ]] && source "$HOME/d.functions.sh"
[[ -f "$HOME/.common-env/config.sh" ]] && source "$HOME/.common-env/config.sh"
[[ -f "$HOME/.common-env/d.exports.sh" ]] && source "$HOME/.common-env/d.exports.sh"
[[ -f "$HOME/d.exports.sh" ]] && source "$HOME/d.exports.sh"
[[ -f "$HOME/.common-env/d.aliases.sh" ]] && source "$HOME/.common-env/d.aliases.sh"
[[ -f "$HOME/d.aliases.sh" ]] && source "$HOME/d.aliases.sh"
[[ -f "$HOME/.common-env/d.functions.sh" ]] && source "$HOME/.common-env/d.functions.sh"
[[ -f "$HOME/d.autostart.sh" ]] && source "$HOME/d.autostart.sh"
[[ -f "$HOME/d.functions.sh" ]] && source "$HOME/d.functions.sh"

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

