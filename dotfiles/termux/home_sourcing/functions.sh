# Managed by dotcli. Do not edit managed entries here.
_dotcli_shell_assets_root="${XDG_CONFIG_HOME:-$HOME/.config}/dotcli/generated/shell-assets/${DOTCLI_CURRENT_HOST:-unknown}/${DOTCLI_CURRENT_CONTEXT:-user}"
[[ -r "$_dotcli_shell_assets_root/host-functions.sh" ]] && source "$_dotcli_shell_assets_root/host-functions.sh"
unset _dotcli_shell_assets_root

# No unmanaged content.

have() { command -v "$1" >/dev/null 2>&1; }
alias_if_have() {
  local name="$1"
  shift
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
  local name="$1" path="$2"
  [[ -d "$path" ]] || return 0
  alias "${name}=cd -- $path"
}
