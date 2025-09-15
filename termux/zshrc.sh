[[ -f "$HOME/.dotfiles/termux/sourcing.sh" ]] && source "$HOME/.dotfiles/termux/sourcing.sh"
#source "$HOME/termux/sourcing.sh"
source "$HOME/.dotfiles/termux/sourcing.sh"



# ─── Environment Setup ─────────────────────────────────────────────
export ENV_PLATAFORM="termux"
export _HOME="$HOME"
export TERM="xterm-256color"

# ─── Folder Watcher Configuration ──────────────────────────────────
WATCH_DIR="$HOME/.zsh-env"
REMOTE_DIR="GDBackup:zsh-env"
BACKUP_DIR="GDBackup:zsh-env-backups"

### End of Zinit's installer chunk
source $HOME/.zsh_plugins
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


 alias tre="erd"

eval $(oh-my-posh init zsh --config .config/oh-my-posh/themes/space.omp.json)
#export OMPTHEME="$HOME/.config/oh-my-posh/themes/space.omp.json"

 # eval "$(oh-my-posh init zsh --config "$OMPTHEME")"

