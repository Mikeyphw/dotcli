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
adbhost() {
  local host_name="${1:-}"
  [[ -n "$host_name" ]] || { print -u2 -- "Usage: adbhost <host> [adb args...]"; return 2; }
  shift || true
  local ip="$(_dotcli_host_value "$host_name" IP)"
  [[ -n "$ip" ]] || { print -u2 -- "No IP configured for host: $host_name"; return 1; }
  command adb -s "${ip}:5555" "$@"
}

adbtermux() {
  adbhost termux "$@"
}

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

# ─── Search & Output ──────────────────────────────────────────────────
alias egrep='egrep --color=auto'
alias fgrep='fgrep --color=auto'
alias grep='grep --color=auto'
