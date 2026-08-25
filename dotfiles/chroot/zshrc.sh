#!/usr/bin/env zsh
export DOTCLI_CURRENT_HOST="${DOTCLI_CURRENT_HOST:-chroot_env}"
source "${XDG_CONFIG_HOME:-$HOME/.config}/dotcli/generated/zsh/current.zsh"
