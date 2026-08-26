#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
usage(){ echo "Usage: $0 [-s|--superuser] <command...>" >&2; exit 2; }
use_sudo=false; args=()
while (($#)); do
  case "$1" in
    -s|--superuser) use_sudo=true; shift;;
    --) shift; args+=("$@"); break;;
    -*) echo "Unknown wrapper option before command: $1" >&2; usage;;
    *) args+=("$@"); break;;
  esac
done
((${#args[@]})) || usage
if $use_sudo; then exec sudo "${args[@]}"; else exec tudo "${args[@]}"; fi
