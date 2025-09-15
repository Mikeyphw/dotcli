# ─── Rust Coreutils Wrapper ────────────────────────────────────────────
rcu() { "$HOME/.cargo/bin/coreutils" "$@"; }

# ─── General Utilities ────────────────────────────────────────────────
alias empty='rcu rm ./* -rv'
alias now='rcu date +"%T"'
alias nowdate='rcu date +"%d-%m-%Y"'
alias nowtime='rcu date +"%T"'
alias path='echo -e ${PATH//:/\\n}'
alias fpath='echo -e ${fpath//\s/\\n}'
alias chex='chmod +x'
alias nano='nano -mc'
alias n='nano -mc'
alias nanol='nano -mcl'
alias nl='nano -mcl'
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
alias .....='cd ../../../../..'
alias ....='cd ../../../../'
alias ...='cd ../../../'
alias ..='cd ..'
alias cd..='cd ..'
alias .4='cd ../../../../'
alias .5='cd ../../../../..'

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
alias rclone='$HOME/.local/bin/specific/rcw'
alias rcp='rclone copy'
alias rls='rclone ls'
alias rlsd='rclone lsd'
alias rrm='rclone delete'
alias rmv='rclone move'
alias rmvt='rclone moveto'
alias rtree='rclone tree'


# ─── Session & Exit ───────────────────────────────────────────────────
alias bye="exit"
alias die="exit"
alias ext="exit"
alias quit="exit"
alias :q="exit"
alias xt="exit"
alias by="exit"

# ─── Configs ───────────────────────────────────────────────────────────
alias zshconfig="nano $HOME/.zshrc"
alias expconfig="nano $HOME/.zsh-env/$ENV_PLATAFORM/exports"
alias aliasconfig="nano $HOME/.zsh-env/$ENV_PLATAFORM/aliases"
alias funcconfig="nano $HOME/.zsh-env/$ENV_PLATAFORM/function"
alias cexpconfig="nano $HOME/.zsh-env/common/exports"
alias caliasconfig="nano $HOME/.zsh-env/common/aliases"
alias cfuncconfig="nano $HOME/.zsh-env/common/function"

# ─── Search & Output ──────────────────────────────────────────────────
alias egrep='egrep --color=auto'
alias fgrep='fgrep --color=auto'
alias grep='grep --color=auto'
