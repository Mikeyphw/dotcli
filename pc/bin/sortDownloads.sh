#!/bin/bash

# Define the Downloads directory
DOWNLOADS_DIR="$HOME/Downloads"

# Change to the Downloads directory
cd "$DOWNLOADS_DIR" || exit

# Create target directories if they don't exist
mkdir -p Videos Compressed Programs Documents SimsFiles Images Others

# Loop through all files in the Downloads directory
for file in *; do
    # Check if it's a file (not a directory) and has a size greater than 0 bytes
    if [ -f "$file" ] && [ -s "$file" ]; then
        # Check if a .part file exists for this file
        base_name="${file%.*}"  # Get the base name without extension
        if [[ ! -f "${base_name}.part" ]]; then
            # Get the file extension
            ext="${file##*.}"

            # Determine the target directory based on the file type
            case "$ext" in
                mp4|mkv|avi|mov|wmv|flv|m4v|webm|mpeg|mpg|3gp|vob|rm|rmvb|ts)
                    mv "$file" Videos/
                    ;;
                zip|tar|gz|bz2|rar|7z|xz|lz|iso)
                    mv "$file" Compressed/
                    ;;
                deb|rpm|exe|msi|sh|apk)
                    mv "$file" Programs/
                    ;;
                jpeg|jpg|png|gif|bmp|tiff|webp|svg|heic|raw|psd|eps|ico|avif)
                    mv "$file" Images/
                    ;;
                package|world|sim)
                    mv "$file" SimsFiles/
                    ;;
                pdf|doc|docx|ppt|pptx|txt|xls|xlsx)
                    mv "$file" Documents/
                    ;;
                *)
                    mv "$file" Others/
                    ;;
            esac
        fi
    fi
done

echo "Files sorted into categories, excluding files with .part counterparts and 0-byte files."
