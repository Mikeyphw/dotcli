# Managed by dotcli. Do not edit managed entries here.
_dotcli_shell_assets_root="${XDG_CONFIG_HOME:-$HOME/.config}/dotcli/generated/shell-assets/${DOTCLI_CURRENT_HOST:-unknown}/${DOTCLI_CURRENT_CONTEXT:-user}"
[[ -r "$_dotcli_shell_assets_root/common-functions.sh" ]] && source "$_dotcli_shell_assets_root/common-functions.sh"
if [[ "${DOTCLI_CURRENT_HOST:-}" != "termux" && "${DOTCLI_CURRENT_HOST:-}" != "termux_root" ]]; then
  [[ -r "$_dotcli_shell_assets_root/pc-common-functions.sh" ]] && source "$_dotcli_shell_assets_root/pc-common-functions.sh"
fi
unset _dotcli_shell_assets_root

# Unmanaged content below.
# === mycli CLI Functions ===
