#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
[[ $# -eq 2 ]] || { echo "Usage: $0 SOURCE DESTINATION" >&2; exit 2; }
source_dir="$(realpath -m -- "$1")"
dest_dir="$(realpath -m -- "$2")"
[[ "$source_dir" != "$dest_dir" ]] || { echo "source and destination must differ" >&2; exit 2; }
[[ -d "$source_dir" ]] || { echo "missing source" >&2; exit 2; }
command -v su >/dev/null || { echo "su required" >&2; exit 127; }

sq(){ local value=${1//\'/\'\\\'\'}; printf "'%s'" "$value"; }
root_cmd(){ su -M -c "$*"; }
root_mountpoint(){ root_cmd "busybox mountpoint -q $(sq "$1")"; }
root_mkdir(){ root_cmd "mkdir -p $(sq "$1")"; }
root_rmdir(){ root_cmd "rmdir $(sq "$1")"; }
root_bind_mount(){ root_cmd "mount --bind $(sq "$1") $(sq "$2")"; }

if root_mountpoint "$dest_dir" >/dev/null 2>&1; then
  echo "destination already mounted; refusing unowned mount" >&2
  exit 1
fi
created=0
if [[ ! -d "$dest_dir" ]]; then
  mkdir -p -- "$dest_dir"
  created=1
fi
cleanup(){ [[ "$created" == 1 ]] && rmdir -- "$dest_dir" 2>/dev/null || true; }
trap cleanup ERR INT TERM
# Never move/delete existing destination contents; bind mounting hides them temporarily.
root_bind_mount "$source_dir" "$dest_dir"
trap - ERR INT TERM
echo "Mounted $source_dir on $dest_dir"
