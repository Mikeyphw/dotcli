alias n='nano'
alias m='micro'
alias gtpl='git pull'
alias gtph='git push'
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
#alias du='dust -r'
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
# ─── Edit Functions for CURRENT ─────────────────────────────
edit_autostart_current() {
  local editor="nano"
  command -v micro >/dev/null && editor="micro"
  $editor -m -l -Y bash "$DTF_AUTOSTART_CURRENT"
}
edit_aliases_current() {
  local editor="nano"
  command -v micro >/dev/null && editor="micro"
  $editor -m -l -Y bash "$DTF_ALIASES_CURRENT"
}
edit_exports_current() {
  local editor="nano"
  command -v micro >/dev/null && editor="micro"
  $editor -m -l -Y bash "$DTF_EXPORTS_CURRENT"
}
edit_functions_current() {
  local editor="nano"
  command -v micro >/dev/null && editor="micro"
  $editor -m -l -Y bash "$DTF_FUNCTIONS_CURRENT"
}
edit_zshconfig_current() {
  local editor="nano"
  command -v micro >/dev/null && editor="micro"
  $editor -m -l -Y bash "$DTF_ZSHCONFIG_CURRENT"
}

# ─── Edit Functions for COMMON ─────────────────────────────
edit_autostart_common() {
  local editor="nano"
  command -v micro >/dev/null && editor="micro"
  $editor -m -l -Y bash "$DTF_AUTOSTART_COMMON"
}
edit_aliases_common() {
  local editor="nano"
  command -v micro >/dev/null && editor="micro"
  $editor -m -l -Y bash "$DTF_ALIASES_COMMON"
}
edit_exports_common() {
  local editor="nano"
  command -v micro >/dev/null && editor="micro"
  $editor -m -l -Y bash "$DTF_EXPORTS_COMMON"
}
edit_functions_common() {
  local editor="nano"
  command -v micro >/dev/null && editor="micro"
  $editor -m -l -Y bash "$DTF_FUNCTIONS_COMMON"
}

# ─── Edit Functions for PC ─────────────────────────────────
edit_autostart_pc() {
  local editor="nano"
  command -v micro >/dev/null && editor="micro"
  $editor -m -l -Y bash "$DTF_AUTOSTART_PC"
}
edit_aliases_pc() {
  local editor="nano"
  command -v micro >/dev/null && editor="micro"
  $editor -m -l -Y bash "$DTF_ALIASES_PC"
}
edit_exports_pc() {
  local editor="nano"
  command -v micro >/dev/null && editor="micro"
  $editor -m -l -Y bash "$DTF_EXPORTS_PC"
}
edit_functions_pc() {
  local editor="nano"
  command -v micro >/dev/null && editor="micro"
  $editor -m -l -Y bash "$DTF_FUNCTIONS_PC"
}
edit_zshconfig_pc() {
  local editor="nano"
  command -v micro >/dev/null && editor="micro"
  $editor -m -l -Y bash "$DTF_ZSHCONFIG_PC"
}

# ─── Edit Functions for TERMUX ─────────────────────────────
edit_autostart_termux() {
  local editor="nano"
  command -v micro >/dev/null && editor="micro"
  $editor -m -l -Y bash "$DTF_AUTOSTART_TERMUX"
}
edit_aliases_termux() {
  local editor="nano"
  command -v micro >/dev/null && editor="micro"
  $editor -m -l -Y bash "$DTF_ALIASES_TERMUX"
}
edit_exports_termux() {
  local editor="nano"
  command -v micro >/dev/null && editor="micro"
  $editor -m -l -Y bash "$DTF_EXPORTS_TERMUX"
}
edit_functions_termux() {
  local editor="nano"
  command -v micro >/dev/null && editor="micro"
  $editor -m -l -Y bash "$DTF_FUNCTIONS_TERMUX"
}
edit_zshconfig_termux() {
  local editor="nano"
  command -v micro >/dev/null && editor="micro"
  $editor -m -l -Y bash "$DTF_ZSHCONFIG_TERMUX"
}

# ─── Edit Functions for CHROOT ─────────────────────────────
edit_autostart_chroot() {
  local editor="nano"
  command -v micro >/dev/null && editor="micro"
  $editor -m -l -Y bash "$DTF_AUTOSTART_CHROOT"
}
edit_aliases_chroot() {
  local editor="nano"
  command -v micro >/dev/null && editor="micro"
  $editor -m -l -Y bash "$DTF_ALIASES_CHROOT"
}
edit_exports_chroot() {
  local editor="nano"
  command -v micro >/dev/null && editor="micro"
  $editor -m -l -Y bash "$DTF_EXPORTS_CHROOT"
}
edit_functions_chroot() {
  local editor="nano"
  command -v micro >/dev/null && editor="micro"
  $editor -m -l -Y bash "$DTF_FUNCTIONS_CHROOT"
}
edit_zshconfig_chroot() {
  local editor="nano"
  command -v micro >/dev/null && editor="micro"
  $editor -m -l -Y bash "$DTF_ZSHCONFIG_CHROOT"
}


# ─── Search & Output ──────────────────────────────────────────────────
alias egrep='egrep --color=auto'
alias fgrep='fgrep --color=auto'
alias grep='grep --color=auto'
