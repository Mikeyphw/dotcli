#!/bin/bash

# Function to copy directory with progress using pv
copy_with_progress() {
    local source="$1"
    local destination="$2"
    
    # Check if source exists
    if [ ! -e "$source" ]; then
        echo "Error: Source '$source' does not exist"
        return 1
    fi
    
    # Handle file copying
    if [ -f "$source" ]; then
        echo "Copying file: $source"
        pv "$source" > "$destination"
        return $?
    fi
    
    # Handle directory copying
    if [ -d "$source" ]; then
        local source_size=$(du -sb "$source" | awk '{print $1}')
        echo "Copying directory: $source (size: $((source_size/1024/1024)) MB)"
        
        # Create parent directory if needed
        mkdir -p "$destination"
        
        # Copy with rsync and pipe to pv for progress
        rsync -aHAX --info=progress2 "$source/" "$destination/" | pv -lep -s $source_size
        
        return $?
    fi
    
    echo "Error: Unknown file-type '$source'"
    return 1
}

# Main script
if [ $# -ne 2 ]; then
    echo "Usage: $0 <source> <destination>"
    exit 1
fi

COPY_SRC="$1"
COPY_DEST="$2"

if copy_with_progress "$COPY_SRC" "$COPY_DEST"; then
    echo -e "\nCopy completed successfully!"
else
    echo -e "\nCopy failed!"
    exit 1
fi
