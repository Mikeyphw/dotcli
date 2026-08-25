#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
[[ $# -eq 1 ]] || { echo "Usage: $0 <directory>" >&2; exit 2; }
DIRECTORY=$(realpath -m -- "$1")
[[ -d "$DIRECTORY" ]] || { echo "Directory not found: $DIRECTORY" >&2; exit 2; }
command -v lsof >/dev/null 2>&1 || { echo "lsof is required to determine whether files are in use" >&2; exit 3; }
identity=$(printf '%s' "$DIRECTORY" | sha256sum | awk '{print substr($1,1,16)}')
lock_root="${TMPDIR:-/data/local/tmp}"
LOCK_FILE="$lock_root/check_files_in_use-${identity}.lock"
mkdir -p "$lock_root"
if [[ -f "$LOCK_FILE" ]]; then
  old_pid=$(cat "$LOCK_FILE" 2>/dev/null || true)
  if [[ "$old_pid" =~ ^[0-9]+$ ]] && kill -0 "$old_pid" 2>/dev/null; then
    echo "Another instance is already monitoring $DIRECTORY (pid $old_pid)" >&2
    exit 1
  fi
  rm -f -- "$LOCK_FILE"
fi
( set -o noclobber; printf '%s\n' "$$" >"$LOCK_FILE" ) 2>/dev/null || { echo "Could not acquire monitor lock" >&2; exit 1; }
work_dir=$(mktemp -d "${TMPDIR:-/data/local/tmp}/check-in-use.XXXXXX")
trap 'rm -rf -- "$work_dir"; rm -f -- "$LOCK_FILE"' EXIT INT TERM

while true; do
  : >"$work_dir/out"
  : >"$work_dir/err"
  set +e
  lsof +D "$DIRECTORY" >"$work_dir/out" 2>"$work_dir/err"
  rc=$?
  set -e
  if [[ $rc -eq 0 ]]; then
    if grep -Fq -- "$DIRECTORY" "$work_dir/out"; then
      echo "Files are still in use in $DIRECTORY. Checking again in 5 seconds..."
      sleep 5
      continue
    fi
    echo "No files are in use in $DIRECTORY. Exiting."
    exit 0
  fi
  # lsof returns 1 for a clean no-match too. Only accept that state when it
  # produced no diagnostic; any diagnostic/nonstandard exit is unknown/unsafe.
  if [[ $rc -eq 1 && ! -s "$work_dir/err" ]]; then
    echo "No files are in use in $DIRECTORY. Exiting."
    exit 0
  fi
  cat "$work_dir/err" >&2 || true
  echo "Unable to determine whether files are in use; refusing to report the directory safe." >&2
  exit 3
done
