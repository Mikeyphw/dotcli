#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
usage(){ echo "Usage: $0 [-s|--superuser] <command...>" >&2; exit 2; }
use_sudo=false
args=()
while (($#)); do
  case "$1" in
    -s|--superuser) use_sudo=true; shift;;
    --) shift; args+=("$@"); break;;
    -*) echo "Unknown wrapper option before command: $1" >&2; usage;;
    *) args+=("$@"); break;;
  esac
done
((${#args[@]})) || usage
sq(){ local value=${1//\'/\'\\\'\'}; printf "'%s'" "$value"; }
join_cmd(){ local out="" arg; for arg in "$@"; do out+="${out:+ }$(sq "$arg")"; done; printf '%s' "$out"; }
if $use_sudo; then
  if command -v su >/dev/null 2>&1; then
    exec su -M -c "$(join_cmd "${args[@]}")"
  fi
  command -v sudo >/dev/null 2>&1 || { echo "su or sudo required for --superuser" >&2; exit 127; }
  exec sudo "${args[@]}"
else
  exec "${args[@]}"
fi
