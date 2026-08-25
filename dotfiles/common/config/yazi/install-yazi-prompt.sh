#!/usr/bin/env bash
set -euo pipefail
fragment_dir="${XDG_CONFIG_HOME:-$HOME/.config}/dotcli/zsh-fragments"
fragment="$fragment_dir/yazi-prompt.zsh"
mkdir -p "$fragment_dir"
cat >"$fragment.tmp.$$" <<'EOF'
# Managed Yazi prompt fragment. Source via Dotcli shell assets.
[[ -r "${XDG_CONFIG_HOME:-$HOME/.config}/yazi/prompt.zsh" ]] && source "${XDG_CONFIG_HOME:-$HOME/.config}/yazi/prompt.zsh"
EOF
mv "$fragment.tmp.$$" "$fragment"
printf 'Installed managed fragment: %s
Re-render Dotcli startup to activate it.
' "$fragment"
