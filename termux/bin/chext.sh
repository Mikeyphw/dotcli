#!/data/data/com.termux/files/usr/bin/bash

# Check if the correct number of arguments is provided
if [ "$#" -ne 2 ]; then
    echo "Usage: $0 <full_file_path> <new_ext>"
    exit 1
fi

# Assign input arguments to variables
FULL_PATH="$1"
NEW_EXT="$2"

# Extract the directory from the full path
DIRECTORY=$(dirname "$FULL_PATH")
FILE_NAME_EXT="${FULL_PATH##*/}"        # Extracts the file name with extension

FILE_NAME="${FILE_NAME_EXT%.*}"  # Removes the extension
# Move (rename) the file
mv "$FULL_PATH" "$DIRECTORY/$FILE_NAME.$NEW_EXT"

# Check if the move was successful
if [ $? -eq 0 ]; then
    echo "File renamed to: $DIRECTORY/$FILE_NAME.$NEW_EXT"
else
    echo "Error: Could not rename the file."
    exit 1
fi
