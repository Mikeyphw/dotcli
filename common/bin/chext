#!/usr/bin/env bash

# Description:
# Renames a file by changing its extension.
# Usage: ./rename_ext.sh <full_file_path> <new_extension>

# Exit immediately if a command exits with a non-zero status
set -e

# Function to show usage
usage() {
    echo "Usage: $0 <full_file_path> <new_extension>"
    exit 1
}

# Check for required arguments
if [ "$#" -ne 2 ]; then
    usage
fi

# Assign input arguments
FULL_PATH="$1"
NEW_EXT="$2"

# Validate file existence
if [ ! -f "$FULL_PATH" ]; then
    echo "Error: File '$FULL_PATH' does not exist."
    exit 2
fi

# Extract directory and filename
DIRECTORY=$(dirname "$FULL_PATH")
FILE_NAME_EXT=$(basename "$FULL_PATH")
FILE_NAME="${FILE_NAME_EXT%.*}"

# Construct new file path
NEW_FILE="$DIRECTORY/$FILE_NAME.$NEW_EXT"

# Rename the file
mv "$FULL_PATH" "$NEW_FILE"

# Confirm success
echo "✅ File renamed to: $NEW_FILE"

