# home_sourcing/aliases.sh
# Zsh-focused (uses [[ ]], print, etc). Source from zsh.

have() { command -v "$1" >/dev/null 2>&1; }

alias_if_have() {
  local name="$1"; shift
  local bin="${1%% *}"
  have "$bin" || return 0
  alias "${name}=$*"
}

alias_if_file() {
  local name="$1" file="$2"
  [[ -x "$file" ]] || return 0
  alias "${name}=$file"
}

alias_cd() {
  local name="$1" dir="$2"
  [[ -d "$dir" ]] || return 0
  alias "${name}=cd ${dir}"
}

_need_pc_value() {
  local field="$1"
  local value="$(_dotcli_host_value "mike_550XDA" "$field")"
  [[ -n "$value" ]] || { print -u2 -- "Missing ${field} for host mike_550XDA."; return 1; }
  print -r -- "$value"
}

# ─── Rsync helpers (functions, not aliases) ───────────────────────
pjct_send() {
  local ssh_target
  local port
  ssh_target="$(dotcli_host_ssh_target "mike_550XDA")" || return 1
  port="$(_need_pc_value PORT)" || return 1
  rsync -avz --delete -e "ssh -p ${port}" "/sdcard/Inventory/" "${ssh_target}:Documents/Projects"
}
send_dtf() {
  local ssh_target
  local port
  local remote_repo_root
  ssh_target="$(dotcli_host_ssh_target "mike_550XDA")" || return 1
  port="$(_need_pc_value PORT)" || return 1
  remote_repo_root="$(_need_pc_value REPO_ROOT)" || return 1
  rsync -avz --delete -e "ssh -p ${port}" "$DOTCLI_REPO_ROOT/" "${ssh_target}:${remote_repo_root}/"
}
get_dtf() {
  local ssh_target
  local port
  local remote_repo_root
  ssh_target="$(dotcli_host_ssh_target "mike_550XDA")" || return 1
  port="$(_need_pc_value PORT)" || return 1
  remote_repo_root="$(_need_pc_value REPO_ROOT)" || return 1
  rsync -avz --delete -e "ssh -p ${port}" "${ssh_target}:${remote_repo_root}/" "$DOTCLI_REPO_ROOT/"
}

# ─── Termux / Android integrations (lazy) ─────────────────────────
alias_if_have copy termux-clipboard-set
alias_if_have xcv termux-clipboard-get
alias_if_have termuxx11 ~/.local/bin/launch-termux-x11.sh
alias_if_file dotsync "$DOTFILES/bin/dotsync"

alias sypython="/usr/bin/python3"
alias sypython3="/usr/bin/python3"
alias sypip="/usr/bin/python3 -m pip"
alias sypip3="/usr/bin/python3 -m pip"
alias ssypython="su -c /usr/bin/python3"
alias ssypython3="su -c /usr/bin/python3"
alias ssypip="su -c /usr/bin/python3 -m pip"
alias ssypip3="su -c /usr/bin/python3 -m pip"

# ─── Privilege helpers (only if they exist) ───────────────────────
alias_if_have td tudo-wrapper
alias_if_have sd sudo-wrapper
alias sus='sudo -E zsh'

# Optional: wrap sudo only if it exists + opt-in
if have sudo && [[ "${TERMUX_WRAP_SUDO:-0}" == "1" ]]; then
  sudo() { command sudo -T --shell=zsh --export-paths="$PATH" "$@"; }
fi

# ─── Navigation ───────────────────────────────────────────────────
alias_cd sdc /sdcard
alias_cd pf  "$PREFIX"
alias_cd archives /data/data/com.termux/cache/apt/archives
alias_cd ss /sdcard/Pictures/Screenshots
alias_cd ms /sdcard/Movies
alias_cd dl /sdcard/Download
alias_cd ds /sdcard/Documents

# ─── Ubuntu shortcuts (lazy) ──────────────────────────────────────
if have start-ubuntu; then
  alias ubntc='start-ubuntu -c'
  alias ubntg='start-ubuntu -g'
  alias ubntl='start-ubuntu -l'
  alias ubntr='start-ubuntu -r'
fi

# ─── System info helpers (functions; args-safe) ───────────────────
alias_if_have neo neofetch

neodebug() { bash ~/.config/neofetch/debug-logo.sh "${1:-}"; }
disk()    { bash ~/.scripts/system/fetch.sh storage; }
battery() { bash ~/.scripts/system/fetch.sh battery; }
fetch()   { bash ~/.scripts/system/fetch.sh "$@"; }

alias_if_have fetchconf 'nano ~/.scripts/system/fetch.sh'

# ─── Package management (lazy) ────────────────────────────────────
alias_if_have pkgi 'pkg i'
alias_if_have pacupg 'pkg upgrade'
alias_if_have pacupd 'pkg update'

if have nala; then
  alias ni='nala install'
  alias hi='nala update && nala upgrade && start-ubuntu -c "sudo nala update && sudo nala upgrade"'
fi

# ─── Toys & visuals (only if scripts exist) ───────────────────────
alias_if_file 256colors2 ~/.scripts/toys/256colors2.pl
alias_if_file bloks ~/.scripts/toys/bloks
alias_if_file colortest ~/.scripts/toys/colortest
alias_if_file colortest-slim ~/.scripts/toys/colortest-slim
alias_if_file colorview ~/.scripts/toys/colorview
alias_if_file colorbars ~/.scripts/toys/colorbars
alias_if_file panes ~/.scripts/toys/panes
alias_if_file pipes1 ~/.scripts/toys/pipes1
alias_if_file pipes2 ~/.scripts/toys/pipes2
alias_if_file pipes2-slim ~/.scripts/toys/pipes2-slim
alias_if_file dna ~/.scripts/toys/dna
alias_if_file ghost ~/.scripts/toys/ghost
alias_if_file jfetch ~/.scripts/toys/jfetch
alias_if_file pacman ~/.scripts/toys/pacman
alias_if_file pipesx ~/.scripts/toys/pipesx
alias_if_file rains ~/.scripts/toys/rains
alias_if_file spacey ~/.scripts/toys/spacey

# ─── Quick config openers (lazy editor) ───────────────────────────
alias_if_have fontused  'cat ~/.config/mytermux/fonts/used.log'
alias_if_have colorused 'cat ~/.config/mytermux/colorscheme/used.log'
alias_if_have zshused   'cat ~/.config/mytermux/zsh/used.log'

alias_if_have mpdconf   'nano ~/.config/mpd/mpd.conf'
alias_if_have mpconf    'nano ~/.termux/usr/etc/mpd.conf'
alias_if_have ncmconf   'nano ~/.config/ncmpcpp/config'

alias_if_have nviminit       'nano ~/.config/nvim/init.lua'
alias_if_have nvimtheme      'nano ~/.config/nvim/lua/chadrc.lua'
alias_if_have nvimplug       'nano ~/.config/nvim/lua/pluginList.lua'
alias_if_have nvimmap        'nano ~/.config/nvim/lua/mappings.lua'
alias_if_have nvimpacnit     'nano ~/.config/nvim/lua/packerInit.lua'
alias_if_have nvimsin        'nano ~/.config/nvim/lua/core/xshin.lua'
alias_if_have nvimhighlight  'nano ~/.config/nvim/lua/hightlights.lua'
alias_if_have nvimcore       'nano ~/.config/nvim/lua/core/init.lua'

alias_if_have neoconf   'nano ~/.config/neofetch/config.conf'
alias_if_have neoscript 'nano ~/.config/neofetch/script.sh'
alias_if_have rxconf    'nano ~/.local/bin/rxfetch'

alias_if_have awesomeconf 'nano ~/.config/awesomeshot/awesomeshot.conf'
alias_if_have loginconf   'nano ~/.scripts/login.sh'
alias_if_have myipconf    'nano ~/.scripts/ip.sh'
alias_if_have termconf    'nano ~/.termux/termux.properties'
alias_if_have schemeconf  'nano ~/.scripts/colorscheme/colors.sh'
alias_if_have fontsconf   'nano ~/.scripts/fonts/fonts.sh'
alias_if_have zshthemeconf 'nano ~/.scripts/zsh/changetheme.sh'

alias_if_have apaconf      'nano $PREFIX/etc/apache2/httpd.conf'
alias_if_have phpmyadminconf 'nano $PREFIX/etc/phpmyadmin/config.inc.php'

# rclone wrapper (lazy)
[[ -x ~/.local/bin/common/rcw ]] && alias rclone='~/.local/bin/common/rcw'
