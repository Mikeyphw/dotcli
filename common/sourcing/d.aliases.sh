if [[ -n $(command -v aria2wget) ]]; then
  alias wget='aria2wget' 
fi

if [[ -n $(command -v aria2curl) ]]; then
  alias curl='aria2curl'
fi

alias n='nano'
alias snano="sudo nano --rcfile=~/.nanorc"
alias qedit="nano --tempfile --backup"
alias sqedit="sudo nano --rcfile=~/.nanorc --tempfile --backup"
# ─── Rust Coreutils Wrapper ────────────────────────────────────────────
rcu() {
  if [[ -f "$HOME/.cargo/bin/coreutils" ]]; then
    "$HOME/.cargo/bin/coreutils" "$@"
  elif command -v coreutils >/dev/null; then
    coreutils "$@"
  else
    echo "coreutils not found" >&2
    return 1
  fi
}

# ─── General Utilities ────────────────────────────────────────────────
alias empty='rcu rm ./* -rv'
alias now='rcu date +"%T"'
alias nowdate='rcu date +"%d-%m-%Y"'
alias nowtime='rcu date +"%T"'
alias path='echo -e ${PATH//:/\\n}'
alias fpath='echo -e ${fpath//\s/\\n}'
alias py='python3'
alias tmuxd='tmux new-session -d -s'
alias refresh="source $HOME/.zshrc"
alias tre='erd -I -d physical -y inverted --truncate -H --hidden'

# ─── Safe File Operations (Rustified) ─────────────────────────────────
alias chmod='chmod --preserve-root'
alias chx='chmod +x'
alias chgrp='chgrp --preserve-root'
alias chown='chown --preserve-root'
alias cp='rcu cp -i'
alias ln='rcu ln -i'
alias mkdir='rcu mkdir -pv'
alias mv='rcu mv -i'
alias rm='rcu rm -I --preserve-root'

# ─── Navigation Shortcuts ─────────────────────────────────────────────
alias cd=z
alias .....='z ../../../../..'
alias ....='z ../../../../'
alias ...='z ../../../'
alias ..='z ..'
alias cd..='z ..'
alias .4='z ../../../../'
alias .5='z ../../../../..'

# ─── Rust-Based Replacements ──────────────────────────────────────────
alias cat='bat --paging=never'
alias du='dust -r'
alias ps='procs'
alias top='btm'         # bottom: terminal monitor
#alias tree='erdtree'    # or tokei for code stats

# ─── Ripgrep + FZF Search Toolkit ─────────────────────────────────────
alias rg='rg --smart-case --line-number --color=always'
alias rgi='rg --ignore-case --line-number --color=always'
alias rgf='rg --files'
alias rgc='rg --count'
alias rge='rg --regexp'
alias rgl='rg --line-number'
alias rgt='rg --type'

# ─── Network & Devices ────────────────────────────────────────────────
alias adb_mobile="adb -s $IP_MOBILE:5555"
alias adb_tv="adb -s $IP_TV:5555"
alias sshpc='ssh_tmux pc'
alias sshmobile='ssh_tmux mobile'
alias sshtv='ssh_tmux tv'
# ─── Rclone Operations ────────────────────────────────────────────────
alias rclone='$HOME/.local/bin/common/rcw'
alias rcp='rcw copy'
alias rls='rcw ls'
alias rlsd='rcw lsd'
alias rrm='rcw delete'
alias rmv='rcw move'
alias rmvt='rcw moveto'
alias rtree='rcw tree'


# ─── Session & Exit ───────────────────────────────────────────────────
alias bye="exit"
alias die="exit"
alias ext="exit"
alias quit="exit"
alias :q="exit"
alias xt="exit"
alias by="exit"

# ─── Configs ───────────────────────────────────────────────────────────
# ─── Nano Edit Aliases for CURRENT ─────────────────────────────
alias edit_autostart_current='nano -m -l -Y bash "$DTF_AUTOSTART_CURRENT"'
alias edit_aliases_current='nano -m -l -Y bash "$DTF_ALIASES_CURRENT"'
alias edit_exports_current='nano -m -l -Y bash "$DTF_EXPORTS_CURRENT"'
alias edit_functions_current='nano -m -l -Y bash "$DTF_FUNCTIONS_CURRENT"'
alias edit_zshconfig_current='nano -m -l -Y bash "$DTF_ZSHCONFIG_CURRENT"'

# ─── Nano Edit Aliases for COMMON ─────────────────────────────
alias edit_autostart_common='nano -m -l -Y bash "$DTF_AUTOSTART_COMMON"'
alias edit_aliases_common='nano -m -l -Y bash "$DTF_ALIASES_COMMON"'
alias edit_exports_common='nano -m -l -Y bash "$DTF_EXPORTS_COMMON"'
alias edit_functions_common='nano -m -l -Y bash "$DTF_FUNCTIONS_COMMON"'

# ─── Nano Edit Aliases for PC ─────────────────────────────────
alias edit_autostart_pc='nano -m -l -Y bash "$DTF_AUTOSTART_PC"'
alias edit_aliases_pc='nano -m -l -Y bash "$DTF_ALIASES_PC"'
alias edit_exports_pc='nano -m -l -Y bash "$DTF_EXPORTS_PC"'
alias edit_functions_pc='nano -m -l -Y bash "$DTF_FUNCTIONS_PC"'
alias edit_zshconfig_pc='nano -m -l -Y bash "$DTF_ZSHCONFIG_PC"'

# ─── Nano Edit Aliases for TERMUX ─────────────────────────────
alias edit_autostart_termux='nano -m -l -Y bash "$DTF_AUTOSTART_TERMUX"'
alias edit_aliases_termux='nano -m -l -Y bash "$DTF_ALIASES_TERMUX"'
alias edit_exports_termux='nano -m -l -Y bash "$DTF_EXPORTS_TERMUX"'
alias edit_functions_termux='nano -m -l -Y bash "$DTF_FUNCTIONS_TERMUX"'
alias edit_zshconfig_termux='nano -m -l -Y bash "$DTF_ZSHCONFIG_TERMUX"'

# ─── Nano Edit Aliases for CHROOT ─────────────────────────────
alias edit_autostart_chroot='nano -m -l -Y bash "$DTF_AUTOSTART_CHROOT"'
alias edit_aliases_chroot='nano -m -l -Y bash "$DTF_ALIASES_CHROOT"'
alias edit_exports_chroot='nano -m -l -Y bash "$DTF_EXPORTS_CHROOT"'
alias edit_functions_chroot='nano -m -l -Y bash "$DTF_FUNCTIONS_CHROOT"'
alias edit_zshconfig_chroot='nano -m -l -Y bash "$DTF_ZSHCONFIG_CHROOT"'


# ─── Search & Output ──────────────────────────────────────────────────
alias egrep='egrep --color=auto'
alias fgrep='fgrep --color=auto'
alias grep='grep --color=auto'
