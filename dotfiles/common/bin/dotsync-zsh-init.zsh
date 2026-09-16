#!/usr/bin/env zsh
# Compatibility shim: Dotcli owns synchronization now.
if [[ "${DOTCLI_AUTO_SYNC:-0}" == 1 ]] && (( $+commands[dotcli] )); then
  dotcli rsync sync --all-hosts || return $?
fi
