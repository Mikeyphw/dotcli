#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
[[ $# -eq 2 ]] || { echo "Usage: $0 SOURCE DESTINATION" >&2; exit 2; }
source_dir="$(realpath -m -- "$1")"; dest_dir="$(realpath -m -- "$2")"
[[ "$source_dir" != "$dest_dir" ]] || { echo "source and destination must differ" >&2; exit 2; }; [[ -d "$source_dir" ]] || { echo "missing source" >&2; exit 2; }
command -v su >/dev/null || { echo "su required" >&2; exit 127; }
if su -M -c "busybox mountpoint -q '$dest_dir'" >/dev/null 2>&1; then echo "destination already mounted; refusing unowned mount" >&2; exit 1; fi
created=0; [[ -d "$dest_dir" ]] || { mkdir -p "$dest_dir"; created=1; }; cleanup(){ [[ "$created" == 1 ]] && rmdir "$dest_dir" 2>/dev/null || true; }; trap cleanup ERR INT TERM
# Never move/delete existing destination contents; bind mounting hides them temporarily.
su -M -c "mount --bind '$source_dir' '$dest_dir'"; trap - ERR INT TERM; echo "Mounted $source_dir on $dest_dir"
