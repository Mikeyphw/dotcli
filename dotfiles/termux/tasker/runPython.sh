#!/data/data/com.termux/files/usr/bin/env bash
set -euo pipefail
(($#)) || { echo "Usage: $0 <python_script> [args...]" >&2; exit 2; }
script=$1; shift
if [[ -f $script ]]; then resolved=$script
elif [[ -f $HOME/.local/bin/$script ]]; then resolved=$HOME/.local/bin/$script
else echo "Python script not found: $script" >&2; exit 1; fi
exec python3 "$resolved" "$@"
