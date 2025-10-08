# ──────────────────────────────────────────────────────────────────────
# ─── TERMUX ALIASES ───────────────────────────────────────────────────
# ──────────────────────────────────────────────────────────────────────

alias pjct_send="rsync -avz --delete -e 'ssh' /sdcard/Inventory mike@$IP_PC:Documents/Projects"
alias send_dtf="rsync -avz --delete -e 'ssh' $TERMUX__HOME/.dotfiles mike@$IP_PC:"
alias get_dtf="rsync -avz --delete -e 'ssh' mike@$IP_PC:.dotfiles $TERMUX__HOME"

# ─── General Aliases ───────────────────────────────────────────────────
alias sudo="sudo -T --shell=zsh --export-paths=\"$PATH\""
alias td="tudo-wrapper"
alias sd="sudo-wrapper"
alias termuxx11="$LOCAL_BIN/launch-termux-x11.sh"
alias copy='termux-clipboard-set'
# alias xcp='termux-clipboard-set'  # commented out
alias xcv='termux-clipboard-get'
alias sdc="cd /sdcard"
alias pf="cd $PREFIX"
alias sus='sudo -E zsh'
alias dust="dust -r"

# ─── Ubuntu Shortcuts ──────────────────────────────────────────────────
alias ubntc="start-ubuntu -c"
alias ubntg="start-ubuntu -g"
alias ubntl="start-ubuntu -l"
alias ubntr="start-ubuntu -r"

# ─── Navigation Shortcuts ──────────────────────────────────────────────
alias archives="cd /data/data/com.termux/cache/apt/archives/"
alias ss="cd /sdcard/Pictures/Screenshots/"
alias ms="cd /sdcard/Movies"
alias dl="cd /sdcard/Download"
alias ds="cd /sdcard/Documents"

# ─── System Info & Fetch ───────────────────────────────────────────────
alias neo="neofetch"
alias neodebug="bash ~/.config/neofetch/debug-logo.sh \$1"
alias disk="bash ~/.scripts/system/fetch.sh storage"
alias battery="bash ~/.scripts/system/fetch.sh battery"
alias fetch="bash ~/.scripts/system/fetch.sh \$@"
alias fetchconf="nano ~/.scripts/system/fetch.sh"

# ─── Package Management ────────────────────────────────────────────────
alias pkgi='pkg i'
alias ni='nala install'
alias hi="nala update && nala upgrade && start-ubuntu -c 'sudo nala update && sudo nala upgrade'"
alias pacupg="pkg upgrade"
alias pacupd="pkg update"

# ─── Toys & Visuals ────────────────────────────────────────────────────
alias 256colors2="~/.scripts/toys/256colors2.pl"
alias bloks="~/.scripts/toys/bloks"
alias colortest="~/.scripts/toys/colortest"
alias colortest-slim="~/.scripts/toys/colortest-slim"
alias colorview="~/.scripts/toys/colorview"
alias colorbars="~/.scripts/toys/colorbars"
alias panes="~/.scripts/toys/panes"
alias pipes1="~/.scripts/toys/pipes1"
alias pipes2="~/.scripts/toys/pipes2"
alias pipes2-slim="~/.scripts/toys/pipes2-slim"
alias dna="~/.scripts/toys/dna"
alias ghost="~/.scripts/toys/ghost"
alias jfetch="~/.scripts/toys/jfetch"
alias pacman="~/.scripts/toys/pacman"
alias pipesx="~/.scripts/toys/pipesx"
alias rains="~/.scripts/toys/rains"
alias spacey="~/.scripts/toys/spacey"

# ─── Configuration Files ───────────────────────────────────────────────
alias fontused="cat ~/.config/mytermux/fonts/used.log"
alias colorused="cat ~/.config/mytermux/colorscheme/used.log"
alias zshused="cat ~/.config/mytermux/zsh/used.log"

alias mpdconf="nano ~/.config/mpd/mpd.conf"
alias mpconf="nano /data/data/com.termux/files/usr/etc/mpd.conf"
alias ncmconf="nano ~/.config/ncmpcpp/config"

alias nviminit="nano ~/.config/nvim/init.lua"
alias nvimtheme="nano ~/.config/nvim/lua/chadrc.lua"
alias nvimplug="nano ~/.config/nvim/lua/pluginList.lua"
alias nvimmap="nano ~/.config/nvim/lua/mappings.lua"
alias nvimpacnit="nano ~/.config/nvim/lua/packerInit.lua"
alias nvimsin="nano ~/.config/nvim/lua/core/xshin.lua"
alias nvimhighlight="nano ~/.config/nvim/lua/hightlights.lua"
alias nvimcore="nano ~/.config/nvim/lua/core/init.lua"

alias neoconf="nano ~/.config/neofetch/config.conf"
alias neoscript="nano ~/.config/neofetch/script.sh"
alias rxconf="nano ~/.local/bin/rxfetch"

alias awesomeconf="nano ~/.config/awesomeshot/awesomeshot.conf"
alias loginconf="nano ~/.scripts/login.sh"
alias myipconf="nano ~/.scripts/ip.sh"
alias termconf="nano ~/.termux/termux.properties"
alias schemeconf="nano ~/.scripts/colorscheme/colors.sh"
alias fontsconf="nano ~/.scripts/fonts/fonts.sh"
alias zshthemeconf="nano ~/.scripts/zsh/changetheme.sh"

alias apaconf="nano $PREFIX/etc/apache2/httpd.conf"
alias phpmyadminconf="nano $PREFIX/etc/phpmyadmin/config.inc.php"
#alias ls='eza $eza_params'
#alias l='eza --git-ignore $eza_params'
#alias ll='eza --all --header --long $eza_params'
#alias llm='eza --all --header --long --sort=modified $eza_params'
#alias la='eza -lbhHigUmuSa'
#alias lx='eza -lbhHigUmuSa@'
#alias lt='eza --tree $eza_params'
#alias tree='eza --tree $eza_params'
alias rclone='$HOME/.local/bin/common/rcw'