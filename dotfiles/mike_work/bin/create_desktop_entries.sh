#!/bin/bash

# Check if at least one argument is provided
if [ "$#" -lt 1 ]; then
    echo "Usage: $0 <file1> <file2> ... <fileN>"
    exit 1
fi

# Create the applications directory if it doesn't exist
mkdir -p "$HOME/.local/share/applications"

# Loop through each file path provided as an argument
for filepath in "$@"; do
    # Check if the file exists
    if [ ! -f "$filepath" ]; then
        echo "File not found: $filepath"
        continue
    fi

    # Extract the file name without path and extension
    filename=$(basename "$filepath")
    name="${filename%.*}"

    # Create the .desktop file content
    desktop_file="$HOME/.local/share/applications/${name}.desktop"
    {
        echo "[Desktop Entry]"
        echo "Name=$name"
        echo "Comment=Open $name"
        echo "Exec=runWithWine \"$filepath\" %f"
        echo "Icon=\"$filepath\""
        echo "StartupWMClass=$name"
        echo "Type=Application"
        echo "Terminal=false"
        echo "MimeType="
    } > "$desktop_file"

    # Make the .desktop file executable
    chmod +x "$desktop_file"

    echo "Created and made executable: $desktop_file"
done
