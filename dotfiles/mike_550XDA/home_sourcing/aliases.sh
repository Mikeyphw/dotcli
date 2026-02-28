# home_sourcing/aliases.sh
# Zsh aliases + small helpers (lazy definitions).

alias smapi_log_scout='/home/mike/Documents/Projects/Mike_SVMods/tools/smapi_log_scout'
alias svdiff_build="diff2git package apply -P ask -B Dev -Z -r /home/mike/Documents/Projects/Mike_SVMods "
alias svdiff_no_build="diff2git package apply -P ask -Z -r /home/mike/Documents/Projects/Mike_SVMods "

have() { command -v "$1" >/dev/null 2>&1; }

alias tar2git='patch2git '
alias zip2git='patch2git ' 

alias_if_have() {
  local name="$1"; shift
  local bin="${1%% *}"
  have "$bin" || return 0
  alias "${name}=$*"
}

_need_var() {
  local var="$1"
  if [[ -z "${(P)var:-}" ]]; then
    print -u2 -- "${var} is not set."
    return 1
  fi
}

# ─── General Utilities ─────────────────────────────────────────────
svgview() {
  local in="${1:-}"
  [[ -n "$in" ]] || { print -u2 -- "Usage: svgview file.svg"; return 2; }
  have convert || { print -u2 -- "Missing: imagemagick (convert)"; return 127; }
  have kitty || { print -u2 -- "Missing: kitty"; return 127; }
  convert "$in" png:- | kitty +kitten icat
}

# Package manager shortcuts (only if tools exist)
if have nala; then
  alias ni='sudo nala install'
  alias apt='nala'
  alias apt-get='nala'
fi

if have flatpak; then
  alias fk='flatpak'
  alias fki='flatpak install'
  alias fkr='flatpak run'
fi

fuy() {
  have nala || { print -u2 -- "Missing: nala"; return 127; }
  sudo nala update && sudo nala upgrade -y
  have flatpak && flatpak update -y
}
fullupdate() {
  have nala || { print -u2 -- "Missing: nala"; return 127; }
  sudo nala update && sudo nala upgrade
  have flatpak && flatpak update
}
hi() {
  fuy || return
  (( $+functions[delCache] )) && delCache
}

# ─── Clipboard ─────────────────────────────────────────────────────
alias_if_have xcpp 'xclip -selection clipboard'
alias_if_have cb 'flatpak run app.getclipboard.Clipboard'

# ─── Encoding helpers (fix broken quoting) ─────────────────────────
encoded() {
  local res="${1:-480p30}"
  python3 ~/.local/bin/common/encode.py ~/dwhelper ~/Videos "$res" d --live-stats
}
encodea() {
  local res="${1:-480p30}"
  python3 ~/.local/bin/common/encode.py ~/dwhelper ~/Videos "$res" a --live-stats
}

# ─── Game Launchers ───────────────────────────────────────────────
sv() {
  local bin="/home/mike/Games/gog/stardew-valley/game/StardewModdingAPI"
  [[ -x "$bin" ]] || { print -u2 -- "Missing: $bin"; return 1; }
  SMAPI_MODS_PATH="$STARDEWMODS" "$bin" "$@"
}

alias w32='WINEPREFIX=$HOME/.wine32'
wineRunnerMan() { wineRunnersManager && source "$HOME/.zshrc"; }

# ─── Sync helpers (convert aliases -> functions; validate vars) ────
pjct_send() {
  _need_var IP_MOBILE || return 1
  rsync -avz --delete -e 'ssh -p 8022' ~/Documents/Projects/Inventory "${IP_MOBILE}:/sdcard"
}
send_dtf() {
  _need_var IP_MOBILE || return 1
  rsync -avz --delete -e 'ssh -p 8022' ~/.dotfiles "${IP_MOBILE}:"
}
get_dtf() {
  _need_var IP_MOBILE || return 1
  rsync -avz --delete -e 'ssh -p 8022' "${IP_MOBILE}:.dotfiles" "$HOME"
}

win_mount()  { vdi_mount_tool --vdi /media/mike/HomeII/VirtualBox_VMs/Win10/Win10.vdi --mountpoint /mnt/windows "$@"; }
win_umount() { vdi_mount_tool --umount --vdi /media/mike/HomeII/VirtualBox_VMs/Win10/Win10.vdi --mountpoint /mnt/windows "$@"; }
