#!/usr/bin/env zsh
set -euo pipefail
# Compatibility entrypoint. Dotcli owns synchronization and success state.
(( $+commands[dotcli] )) || { print -u2 'dotcli not found'; exit 127; }
exec dotcli rsync sync --all-hosts
