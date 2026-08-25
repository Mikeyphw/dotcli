#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
[[ $# -eq 1 ]] || { echo "Usage: $0 <directory>" >&2; exit 2; }
DIRECTORY=$(realpath -m -- "$1")
[[ -d "$DIRECTORY" ]] || { echo "Directory not found: $DIRECTORY" >&2; exit 2; }
identity=$(printf '%s' "$DIRECTORY" | sha256sum | awk '{print substr($1,1,16)}')
lock_root="${TMPDIR:-/data/local/tmp}"; LOCK_FILE="$lock_root/check_files_in_use-${identity}.lock"
mkdir -p "$lock_root"
( set -o noclobber; printf '%s\n' "$$" >"$LOCK_FILE" ) 2>/dev/null || { echo "Another instance is already monitoring $DIRECTORY" >&2; exit 1; }
trap 'rm -f -- "$LOCK_FILE"' EXIT INT TERM
while lsof +D "$DIRECTORY" 2>/dev/null | grep -Fq -- "$DIRECTORY"; do echo "Files are still in use in $DIRECTORY. Checking again in 5 seconds..."; sleep 5; done
echo "No files are in use in $DIRECTORY. Exiting."
