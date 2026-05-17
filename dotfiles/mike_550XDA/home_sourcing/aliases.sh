# Managed by dotcli. Do not edit managed entries here.
_dotcli_shell_assets_root="${XDG_CONFIG_HOME:-$HOME/.config}/dotcli/generated/shell-assets/${DOTCLI_CURRENT_HOST:-unknown}/${DOTCLI_CURRENT_CONTEXT:-user}"
[[ -r "$_dotcli_shell_assets_root/host-functions.sh" ]] && source "$_dotcli_shell_assets_root/host-functions.sh"
[[ -r "$_dotcli_shell_assets_root/host-aliases.sh" ]] && source "$_dotcli_shell_assets_root/host-aliases.sh"
unset _dotcli_shell_assets_root

# Unmanaged content below.
# home_sourcing/aliases.sh
# Zsh aliases + small helpers (lazy definitions).

have() { command -v "$1" >/dev/null 2>&1; }




# ─── General Utilities ─────────────────────────────────────────────

# Package manager shortcuts (only if tools exist)
if have nala; then
  alias apt-get='nala'
fi

if have flatpak; then
fi


# ─── Clipboard ─────────────────────────────────────────────────────
alias_if_have xcpp 'xclip -selection clipboard'
alias_if_have cb 'flatpak run app.getclipboard.Clipboard'

# ─── Encoding helpers (fix broken quoting) ─────────────────────────

# ─── Game Launchers ───────────────────────────────────────────────

wineRunnerMan() { wineRunnersManager && source "$HOME/.zshrc"; }

# ─── Sync helpers (convert aliases -> functions; validate vars) ────


win_mount()  { vdi_mount_tool --vdi "${WIN10_VDI:-$HOMEII/VirtualBox_VMs/Win10/Win10.vdi}" --mountpoint /mnt/windows "$@"; }
win_umount() { vdi_mount_tool --umount --vdi "${WIN10_VDI:-$HOMEII/VirtualBox_VMs/Win10/Win10.vdi}" --mountpoint /mnt/windows "$@"; }
