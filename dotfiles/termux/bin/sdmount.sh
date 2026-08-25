#!/data/data/com.termux/files/usr/bin/sh

# Colors for output
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color
TERMUX=/data/user/0/com.termux/files/usr/bin
# Base mount paths
BASE_PATHS=(
  "/mnt/runtime/default/emulated/0"
  "/mnt/runtime/read/emulated/0"
  "/mnt/runtime/write/emulated/0"
)

# Log file location
LOG_DIR="/sdcard/.logs"
LOG_FILE="$LOG_DIR/mount_script.log"

# Ensure log directory exists
mkdir -p "$LOG_DIR"

# Show help
show_help() {
  echo "Usage:"
  echo "  $0 /path/to/source folderName     # Mount"
  echo "  $0 --umount folderName            # Unmount"
  echo "  $0 --help                         # Show this help"
}


validate_folder() {
  local folder="$1"
  case "$folder" in
    ''|.|..|*/*|*\\*) echo -e "${RED}Error: folder must be exactly one path component.${NC}" >&2; exit 1;;
  esac
}

# Mount function
mount_paths() {
  local source="$1"
  local folder="$2"
  validate_folder "$folder"

  if [ ! -d "$source" ]; then
    echo -e "${RED}Error: Source path '$source' does not exist.${NC}"
    exit 1
  fi

  for base in "${BASE_PATHS[@]}"; do
    target="$base/$folder"

    sudo mkdir -p "$target"

    #if su -M -c "busybox mountpoint -q '$target'"; then
      #echo -e "${YELLOW}Already mounted: $target${NC}"
    #else
      su --mount-master -c "$TERMUX/sudo mount -o bind '$source' '$target'"
      su -M -c "chmod 0771 '$target'"  # Set appropriate permissions
      echo -e "${GREEN}Mounted $source to $target${NC}"
      echo "$(date): Mounted $source to $target" >> "$LOG_FILE"
    #fi
  done
}

# Unmount function
umount_paths() {
  local folder="$1"
  validate_folder "$folder"

  for base in "${BASE_PATHS[@]}"; do
    target="$base/$folder"

    if su -M -c "busybox mountpoint -q '$target'"; then
      su -M -c "busybox umount '$target'"
      echo -e "${GREEN}Unmounted $target${NC}"
      echo "$(date): Unmounted $target" >> "$LOG_FILE"

      # Optional cleanup
      su -M -c "rmdir '$target'" && echo -e "${YELLOW}Removed empty folder $target${NC}"
    else
      echo -e "${YELLOW}Not mounted: $target${NC}"
    fi
  done
}

# Main logic
case "$1" in
  --help)
    show_help
    ;;
  --umount)
    if [ -z "$2" ]; then
      echo -e "${RED}Error: Folder name required for unmounting.${NC}"
      exit 1
    fi
    umount_paths "$2"
    ;;
  *)
    if [ -z "$1" ] || [ -z "$2" ]; then
      show_help
      exit 1
    fi
    mount_paths "$1" "$2"
    ;;
esac
