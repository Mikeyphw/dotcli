# Managed by dotcli. Do not edit managed entries here.
_dotcli_shell_assets_root="${XDG_CONFIG_HOME:-$HOME/.config}/dotcli/generated/shell-assets/${DOTCLI_CURRENT_HOST:-unknown}/${DOTCLI_CURRENT_CONTEXT:-user}"
[[ -r "$_dotcli_shell_assets_root/common-functions.sh" ]] && source "$_dotcli_shell_assets_root/common-functions.sh"
[[ -r "$_dotcli_shell_assets_root/common-aliases.sh" ]] && source "$_dotcli_shell_assets_root/common-aliases.sh"
if [[ "${DOTCLI_CURRENT_HOST:-}" != "termux" && "${DOTCLI_CURRENT_HOST:-}" != "termux_root" ]]; then
  [[ -r "$_dotcli_shell_assets_root/pc-common-functions.sh" ]] && source "$_dotcli_shell_assets_root/pc-common-functions.sh"
  [[ -r "$_dotcli_shell_assets_root/pc-common-aliases.sh" ]] && source "$_dotcli_shell_assets_root/pc-common-aliases.sh"
fi
unset _dotcli_shell_assets_root

# Unmanaged content below.
# ─── Rust Coreutils Wrapper ────────────────────────────────────────────

# ─── General Utilities ────────────────────────────────────────────────

# ─── dotcli Shortcuts ────────────────────────────────────────────────





# ─── Safe File Operations (Rustified) ─────────────────────────────────

# ─── Navigation Shortcuts ─────────────────────────────────────────────
alias .....='z ../../../../..'
alias ....='z ../../../../'
alias ...='z ../../../'
alias ..='z ..'
alias cd..='z ..'
alias .4='z ../../../../'
alias .5='z ../../../../..'

# ─── Rust-Based Replacements ──────────────────────────────────────────
#alias du='dust -r'
#alias tree='erdtree'    # or tokei for code stats

# ─── Ripgrep + FZF Search Toolkit ─────────────────────────────────────

# ─── Network & Devices ────────────────────────────────────────────────


# ─── Rclone Operations ────────────────────────────────────────────────


# ─── Session & Exit ───────────────────────────────────────────────────
alias :q="exit"

# ─── Search & Output ──────────────────────────────────────────────────
