#!/bin/zsh

# -------------------------------
# rclone_move.zsh
# Move files from rclone remote with optional flags
# -------------------------------

# Enable debug mode (optional)
#set -x

# Help text
if [[ "$1" == "--help" ]]; then
  echo ""
  echo "Usage:"
  echo "  $0 [--dry-run] [--ignore-existing] [--progress] <remote> <filter> <destination> <limit>"
  echo ""
  echo "Description:"
  echo "  Moves up to <limit> files from a remote using rclone, matching the <filter> pattern."
  echo "  Handles filenames with spaces and supports optional flags."
  echo ""
  echo "Positional Arguments:"
  echo "  <remote>           Name of the rclone remote (e.g., GDDavys)"
  echo "  <filter>           File pattern to match (e.g., \"*.mp4\")"
  echo "  <destination>      Local directory to move files into"
  echo "  <limit>            Number of files to move"
  echo ""
  echo "Optional Flags:"
  echo "  --dry-run          Simulate the move without making changes"
  echo "  --ignore-existing  Skip files that already exist in the destination"
  echo "  --progress         Show a detailed progress bar using pv"
  echo ""
  echo "Example:"
  echo "  $0 --progress --ignore-existing GDDavys \"*.mp4\" ./videos 10"
  echo ""
  exit 0
fi

# Initialize flags
DRY_RUN=""
IGNORE_EXISTING=""
SHOW_PROGRESS=false

# Parse optional flags
while [[ "$1" == --* ]]; do
  case "$1" in
    --dry-run) DRY_RUN="--dry-run"; shift ;;
    --ignore-existing) IGNORE_EXISTING="--ignore-existing"; shift ;;
    --progress) SHOW_PROGRESS=true; shift ;;
    *) echo "Unknown option: $1. Use --help for usage."; exit 1 ;;
  esac
done

# Validate positional arguments
if [[ $# -ne 4 ]]; then
  echo "Error: Missing required arguments. Use --help for usage."
  exit 1
fi

REMOTE="$1"
FILTER="$2"
DEST="$3"
LIMIT="$4"

# Create destination directory if it doesn't exist
mkdir -p "$DEST"

# List files to move
echo "Fetching file list from remote..."
FILE_LIST=$(rclone ls "$REMOTE:" --include "$FILTER" | head -n "$LIMIT" | \
  awk '{for (i=2; i<=NF; i++) printf "%s%s", $i, (i<NF?" ":"\n")}')

# Count files
FILE_COUNT=$(echo "$FILE_LIST" | wc -l)

# Move files with optional progress bar
if $SHOW_PROGRESS; then
  echo "$FILE_LIST" | pv -l -s "$FILE_COUNT" | \
  while IFS= read -r file; do
    echo "Moving: $file"
    rclone move "$REMOTE:$file" "$DEST" \
      $DRY_RUN \
      $IGNORE_EXISTING \
      --progress \
      --transfers=4 \
      --multi-thread-streams=4 \
      --tpslimit=10 \
     --tpslimit-burst=20 \
     --bwlimit=off \
     --timeout=1m \
    --retries=5 
  done
else
  echo "$FILE_LIST" | \
  while IFS= read -r file; do
    echo "Moving: $file"
    rclone move "$REMOTE:$file" "$DEST" \
      $DRY_RUN \
      $IGNORE_EXISTING \
     --progress \
     --transfers=4 \
     --multi-thread-streams=4 \
     --tpslimit=10 \
     --tpslimit-burst=20 \
     --bwlimit=off \
     --timeout=1m \
     --retries=5 
  done
fi
