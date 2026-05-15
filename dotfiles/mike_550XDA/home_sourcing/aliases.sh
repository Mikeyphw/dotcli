# home_sourcing/aliases.sh
# Zsh aliases + small helpers (lazy definitions).

alias smapi_log_scout='$ZIP2GIT_REPO/tools/smapi_log_scout'
alias dev_dtbuild='dotnet build -c Dev '
alias dtbuild='dotnet build '
alias stardrop='$HOMEII/mike/Downloads/Stardrop-linux-x64/Stardrop/Internal'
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
  python3 "$HOME/.local/bin/common/encode.py" "$DWHELPER" "$VIDEOS" "$res" d --live-stats
}
encodea() {
  local res="${1:-480p30}"
  python3 "$HOME/.local/bin/common/encode.py" "$DWHELPER" "$VIDEOS" "$res" a --live-stats
}

# ─── Game Launchers ───────────────────────────────────────────────
sv() {
  local bin="${STARDEW_SMAPI_BIN:-$GAMES/gog/stardew-valley/game/StardewModdingAPI}"
  [[ -x "$bin" ]] || { print -u2 -- "Missing: $bin"; return 1; }
  SMAPI_MODS_PATH="$STARDEWMODS" "$bin" "$@"
}

alias w32='WINEPREFIX=$HOME/.wine32'
wineRunnerMan() { wineRunnersManager && source "$HOME/.zshrc"; }

# ─── Sync helpers (convert aliases -> functions; validate vars) ────
_need_host_value() {
  local host_name="$1" field="$2"
  local value="$(_dotcli_host_value "$host_name" "$field")"
  [[ -n "$value" ]] || { print -u2 -- "Missing ${field} for host ${host_name}."; return 1; }
  print -r -- "$value"
}

pjct_send() {
  local target_host="termux"
  local ssh_target
  local port
  ssh_target="$(dotcli_host_ssh_target "$target_host")" || return 1
  port="$(_need_host_value "$target_host" PORT)" || return 1
  rsync -avz --delete -e "ssh -p ${port}" "$DOCUMENTS/Projects/Inventory" "${ssh_target}:/sdcard"
}
send_dtf() {
  local target_host="termux"
  local ssh_target
  local port
  local remote_repo_root
  ssh_target="$(dotcli_host_ssh_target "$target_host")" || return 1
  port="$(_need_host_value "$target_host" PORT)" || return 1
  remote_repo_root="$(_need_host_value "$target_host" REPO_ROOT)" || return 1
  rsync -avz --delete -e "ssh -p ${port}" "$DOTCLI_REPO_ROOT/" "${ssh_target}:${remote_repo_root}/"
}
get_dtf() {
  local target_host="termux"
  local ssh_target
  local port
  local remote_repo_root
  ssh_target="$(dotcli_host_ssh_target "$target_host")" || return 1
  port="$(_need_host_value "$target_host" PORT)" || return 1
  remote_repo_root="$(_need_host_value "$target_host" REPO_ROOT)" || return 1
  rsync -avz --delete -e "ssh -p ${port}" "${ssh_target}:${remote_repo_root}/" "$DOTCLI_REPO_ROOT/"
}

win_mount()  { vdi_mount_tool --vdi "${WIN10_VDI:-$HOMEII/VirtualBox_VMs/Win10/Win10.vdi}" --mountpoint /mnt/windows "$@"; }
win_umount() { vdi_mount_tool --umount --vdi "${WIN10_VDI:-$HOMEII/VirtualBox_VMs/Win10/Win10.vdi}" --mountpoint /mnt/windows "$@"; }
