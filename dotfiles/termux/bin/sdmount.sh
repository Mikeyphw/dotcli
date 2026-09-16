#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
BASE_PATHS=("/mnt/runtime/default/emulated/0" "/mnt/runtime/read/emulated/0" "/mnt/runtime/write/emulated/0")
LOG_DIR="${SDMOUNT_LOG_DIR:-/sdcard/.logs}"; LOG_FILE="$LOG_DIR/mount_script.log"; mkdir -p "$LOG_DIR" 2>/dev/null || true
STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/dotcli/sdmount"
mkdir -p "$STATE_DIR"
usage(){ echo "Usage: $0 SOURCE folder | $0 --umount folder"; }
validate_folder(){ case "${1:-}" in ''|.|..|*/*|*\\*) echo "folder must be exactly one path component" >&2; return 2;; esac; }
sq(){ local value=${1//\'/\'\\\'\'}; printf "'%s'" "$value"; }
root_cmd(){ su -M -c "$1"; }
is_mountpoint(){ root_cmd "busybox mountpoint -q $(sq "$1")" >/dev/null 2>&1; }
mount_id(){ local p="$1"; p=${p//\\/\\134}; p=${p// /\\040}; p=${p//$'\t'/\\011}; p=${p//$'\n'/\\012}; awk -v p="$p" '$5 == p {print $1; exit}' /proc/self/mountinfo 2>/dev/null || true; }
state_file_for(){ local identity; identity=$(printf '%s' "$1" | sha256sum | awk '{print substr($1,1,24)}'); printf '%s/%s.state\n' "$STATE_DIR" "$identity"; }
mount_paths(){
 local source="$1" folder="$2" target state_file state_tmp id; local -a owned=() made=() records=(); validate_folder "$folder"; [[ -d "$source" ]] || { echo "missing source: $source" >&2; return 2; }
 command -v su >/dev/null || { echo "su required" >&2; return 127; }
 state_file=$(state_file_for "$folder")
 [[ ! -e "$state_file" ]] || { echo "Dotcli ownership state already exists for $folder; unmount/reconcile first" >&2; return 1; }
 cleanup(){ local i; for ((i=${#owned[@]}-1;i>=0;i--)); do root_cmd "busybox umount $(sq "${owned[i]}")" >/dev/null 2>&1 || true; done; for ((i=${#made[@]}-1;i>=0;i--)); do root_cmd "rmdir $(sq "${made[i]}")" >/dev/null 2>&1 || true; done; rm -f -- "${state_tmp:-}"; }
 trap cleanup ERR INT TERM
 for base in "${BASE_PATHS[@]}"; do
   target="$base/$folder"
   is_mountpoint "$target" && { echo "refusing pre-existing mount: $target" >&2; return 1; }
   if [[ ! -d "$target" ]]; then root_cmd "mkdir -p $(sq "$target")"; made+=("$target"); fi
   root_cmd "mount --bind $(sq "$source") $(sq "$target")"; owned+=("$target")
   id=$(mount_id "$target"); [[ -n "$id" ]] || { echo "could not verify mount identity for $target" >&2; return 1; }
   records+=("$target"$'\t'"$id")
   root_cmd "chmod 0771 $(sq "$target")"
   printf '%s Mounted %s -> %s\n' "$(date)" "$source" "$target" >> "$LOG_FILE" 2>/dev/null || true
 done
 state_tmp="$state_file.tmp.$$"
 {
   printf 'folder\t%s\n' "$folder"
   printf 'source\t%s\n' "$(realpath -m -- "$source")"
   printf '%s\n' "${records[@]}"
 } >"$state_tmp"
 mv -f -- "$state_tmp" "$state_file"
 trap - ERR INT TERM
}
umount_paths(){
 local folder="$1" target expected_id current_id state_file kind value rc=0
 local -A owned_ids=()
 validate_folder "$folder"; state_file=$(state_file_for "$folder")
 [[ -f "$state_file" ]] || { echo "No Dotcli ownership state for $folder; refusing unowned unmount" >&2; return 2; }
 while IFS=$'\t' read -r kind value; do
   case "$kind" in
     folder) [[ "$value" == "$folder" ]] || { echo "ownership state folder mismatch" >&2; return 1; };;
     source) :;;
     /*) owned_ids["$kind"]="$value";;
   esac
 done <"$state_file"
 for base in "${BASE_PATHS[@]}"; do
   target="$base/$folder"; expected_id="${owned_ids[$target]:-}"
   [[ -n "$expected_id" ]] || { echo "ownership state missing target: $target" >&2; rc=1; continue; }
   if is_mountpoint "$target"; then
     current_id=$(mount_id "$target")
     if [[ -z "$current_id" || "$current_id" != "$expected_id" ]]; then
       echo "Refusing to unmount replacement/unowned mount: $target" >&2; rc=1; continue
     fi
     if root_cmd "busybox umount $(sq "$target")"; then root_cmd "rmdir $(sq "$target")" >/dev/null 2>&1 || true; else echo "Failed to unmount $target" >&2; rc=1; fi
   fi
 done
 [[ $rc -eq 0 ]] && rm -f -- "$state_file"
 return "$rc"
}
case "${1:-}" in --help|-h) usage;; --umount) [[ $# -eq 2 ]] || { usage >&2; exit 2; }; umount_paths "$2";; '') usage >&2; exit 2;; *) [[ $# -eq 2 ]] || { usage >&2; exit 2; }; mount_paths "$1" "$2";; esac
