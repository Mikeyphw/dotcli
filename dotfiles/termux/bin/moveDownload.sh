#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
LOG="/storage/emulated/0/.logs/sort.log"; mkdir -p "$(dirname "$LOG")"
log(){ printf '%s - %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >>"$LOG"; }
trim(){ local v="$*"; v="${v#"${v%%[![:space:]]*}"}"; v="${v%"${v##*[![:space:]]}"}"; printf '%s' "$v"; }
[[ $# -ge 3 ]] || { log "Usage: $0 source_file new_filename target_dir"; exit 1; }
SOURCE_FILE=$(trim "$1"); NEW_FILENAME=$(trim "$2"); TARGET_DIR=$(trim "$3")
[[ -e "$SOURCE_FILE" ]] || { log "Source file does not exist: $SOURCE_FILE"; exit 1; }
[[ -n "$NEW_FILENAME" && "$NEW_FILENAME" != */* ]] || { log "Invalid new filename"; exit 1; }
[[ -n "$TARGET_DIR" ]] || { log "Target directory is empty"; exit 1; }
# Only relative Android convenience paths are rooted under shared storage.
[[ "$TARGET_DIR" = /* ]] || TARGET_DIR="/storage/emulated/0/$TARGET_DIR"
mkdir -p -- "$TARGET_DIR"
FINAL_TARGET="$TARGET_DIR/$NEW_FILENAME"
if [[ -e "$FINAL_TARGET" || -L "$FINAL_TARGET" ]]; then log "Destination exists; refusing overwrite: $FINAL_TARGET"; exit 3; fi
log "Moving $SOURCE_FILE -> $FINAL_TARGET"
mv -- "$SOURCE_FILE" "$FINAL_TARGET"
printf 'Moved %s to %s successfully.\n' "$SOURCE_FILE" "$FINAL_TARGET"
