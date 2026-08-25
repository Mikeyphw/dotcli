#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
[[ $# -eq 1 ]] || { echo "Usage: $0 <directory>" >&2; exit 2; }
DIRECTORY=$(realpath -m -- "$1")
[[ -d "$DIRECTORY" ]] || { echo "Directory not found: $DIRECTORY" >&2; exit 2; }
identity=$(printf '%s' "$DIRECTORY" | sha256sum | awk '{print substr($1,1,16)}')
lock_root="${TMPDIR:-/data/local/tmp}"; LOCK_FILE="$lock_root/check_files_in_use-${identity}.lock"
mkdir -p "$lock_root"
if [[ -f "$LOCK_FILE" ]]; then
  old_pid=$(cat "$LOCK_FILE" 2>/dev/null || true)
  if [[ "$old_pid" =~ ^[0-9]+$ ]] && kill -0 "$old_pid" 2>/dev/null; then
    echo "Another instance is already monitoring $DIRECTORY (pid $old_pid)" >&2; exit 1
  fi
  rm -f -- "$LOCK_FILE"
fi
( set -o noclobber; printf '%s\n' "$$" >"$LOCK_FILE" ) 2>/dev/null || { echo "Could not acquire monitor lock" >&2; exit 1; }
trap 'rm -f -- "$LOCK_FILE"' EXIT INT TERM
while lsof +D "$DIRECTORY" 2>/dev/null | grep -Fq -- "$DIRECTORY"; do echo "Files are still in use in $DIRECTORY. Checking again in 5 seconds..."; sleep 5; done
echo "No files are in use in $DIRECTORY. Exiting."
