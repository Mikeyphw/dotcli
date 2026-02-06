#!/data/data/com.termux/files/usr/bin/bash

# Usage: ./move_files.sh source_file new_filename

LOG="/storage/emulated/0/.logs/sort.log"

# Function to add timestamp to log entries
log_with_timestamp() {
    echo "$(date '+%Y-%m-%d %H:%M:%S') - $1" >> "$LOG"
}

# Clear the log file at the start
: > "$LOG"
log_with_timestamp "Script started"

# Function to trim whitespace and newlines from a string
trim() {
    local var="$*"
    # remove leading/trailing whitespace and newlines
    var="${var#"${var%%[![:space:]]*}"}"   # leading spaces
    var="${var%"${var##*[![:space:]]}"}"   # trailing spaces
    echo -n "$var"
}

# Trim and assign input parameters
SOURCE_FILE=$(trim "$1")
NEW_FILENAME=$(trim "$2")

# Log the input parameters
log_with_timestamp "SOURCE_FILE=[${SOURCE_FILE}]"
log_with_timestamp "NEW_FILENAME=[${NEW_FILENAME}]"

# Check for required arguments
if [[ -z "$SOURCE_FILE" || -z "$NEW_FILENAME" ]]; then
    log_with_timestamp "Usage: $0 source_file new_filename"
    exit 1
fi

# Check if source file exists
if [[ ! -e "$SOURCE_FILE" ]]; then
    log_with_timestamp "Source file does not exist: $SOURCE_FILE"
    exit 1
fi

# Determine the basename of the source file
SOURCE_BASENAME=$(basename "$SOURCE_FILE")


# Read and trim directory path from the file
TARGET_DIR=$(trim "$3")

# Check if the path starts with "/storage"
if [[ ! "$TARGET_DIR" =~ ^/storage ]]; then
    TARGET_DIR="/storage/emulated/0/$TARGET_DIR"
fi

log_with_timestamp "TARGET_DIR=[${TARGET_DIR}]"

if [[ -z "$TARGET_DIR" ]]; then
    log_with_timestamp "Destination directory path in $DEST_FILE is empty"
    exit 1
fi

# Create the target directory if it doesn't exist
if [[ ! -d "$TARGET_DIR" ]]; then
    mkdir -p "$TARGET_DIR"
    if [[ $? -ne 0 ]]; then
        log_with_timestamp "Failed to create target directory: $TARGET_DIR"
        exit 1
    fi
fi

# Define temporary target path before renaming
TEMP_TARGET="$TARGET_DIR/$SOURCE_BASENAME"

# Move the source file to target directory
log_with_timestamp "Moving file from \"$SOURCE_FILE\" to \"$TEMP_TARGET\""
mv "$SOURCE_FILE" "$TEMP_TARGET" >> "$LOG" 2>&1

if [[ $? -ne 0 ]]; then
    log_with_timestamp "Failed to move $SOURCE_FILE to $TEMP_TARGET"
    exit 1
fi

# Only rename if the new filename is different from the source basename
if [[ "$NEW_FILENAME" != "$SOURCE_BASENAME" ]]; then
    FINAL_TARGET="$TARGET_DIR/$NEW_FILENAME"
    log_with_timestamp "Renaming \"$TEMP_TARGET\" to \"$FINAL_TARGET\""
    mv -f "$TEMP_TARGET" "$FINAL_TARGET" >> "$LOG" 2>&1

    if [[ $? -ne 0 ]]; then
        log_with_timestamp "Failed to rename $TEMP_TARGET to $FINAL_TARGET"
        exit 1
    fi
    log_with_timestamp "Moved: $SOURCE_FILE to $FINAL_TARGET"
    echo "Moved $SOURCE_FILE to $FINAL_TARGET successfully."
else
    log_with_timestamp "New filename is the same as the source basename, skipping renaming step."
    log_with_timestamp "Moved: $SOURCE_FILE to $TEMP_TARGET"
    echo "Moved $SOURCE_FILE to $TEMP_TARGET successfully."
fi

# Delete the destination directory file after successful move
rm -f "$DEST_FILE"
if [[ $? -ne 0 ]]; then
    log_with_timestamp "Warning: Failed to delete destination directory file $DEST_FILE"
else
    log_with_timestamp "Deleted destination directory file $DEST_FILE"
fi
