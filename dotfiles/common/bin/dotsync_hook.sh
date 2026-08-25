#!/usr/bin/env zsh
set -euo pipefail
(( $+commands[dotcli] )) || { print -u2 'dotcli not found'; exit 127; }
state_dir="${XDG_STATE_HOME:-$HOME/.local/state}/dotcli"
mkdir -p "$state_dir"
if dotcli rsync sync --all-hosts; then
  printf '%s
' "$(date +%s)" >"$state_dir/dotsync-last-success.tmp.$$"
  mv "$state_dir/dotsync-last-success.tmp.$$" "$state_dir/dotsync-last-success"
else
  exit $?
fi
