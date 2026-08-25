#!/usr/bin/env zsh
export DOTCLI_CURRENT_HOST="${DOTCLI_CURRENT_HOST:-mike_androidos}"
export DOTCLI_CURRENT_CONTEXT="${DOTCLI_CURRENT_CONTEXT:-user}"
_dotcli_current="${XDG_CONFIG_HOME:-$HOME/.config}/dotcli/generated/zsh/current.zsh"
if [[ -r "$_dotcli_current" && -z "${DOTCLI_CURRENT_ZSH_SOURCED:-}" ]]; then
  typeset -gx DOTCLI_CURRENT_ZSH_SOURCED=1
  source "$_dotcli_current"
fi
unset _dotcli_current
