#!/data/data/com.termux/files/usr/bin/bash

# Attempt to unmount the destination folder
su -M -c "umount '$2'" 2>/dev/null

# Create source directory if it doesn't exist (needed for mv operation)
mkdir -p "$1"

# Check if destination exists and has content
if [ -d "$2" ] && [ "$(ls -A "$2" 2>/dev/null)" ]; then
    # Move contents from destination to source
    # Using find to handle cases where destination might contain subdirectories
    find "$2" -mindepth 1 -maxdepth 1 -exec mv -t "$1" {} +
fi

# Create destination directory if it doesn't exist
mkdir -p "$2"

# Mount the source folder to the destination folder
su -M -c "mount --bind '$1' '$2'"
