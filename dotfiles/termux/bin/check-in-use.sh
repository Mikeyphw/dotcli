#!/data/data/com.termux/files/usr/bin/bash

# Directory to monitor
DIRECTORY="$1"

# Lock file path
LOCK_FILE="/data/local/tmp/check_files_in_use-$1.lock"

# Function to check if any files are in use
check_files_in_use() {
    # Use lsof to check for open files in the directory
    lsof +D "$DIRECTORY" | grep -q "$DIRECTORY"
}

# Check for existing lock file
if [ -f "$LOCK_FILE" ]; then
    echo "Another instance is already running (lock file exists: $LOCK_FILE)"
    exit 1
fi

# Create lock file
trap 'rm -f "$LOCK_FILE"; exit' INT TERM EXIT
touch "$LOCK_FILE"

# Loop until no files are in use
while check_files_in_use; do
    echo "Files are still in use in $DIRECTORY. Checking again in 5 seconds..."
    sleep 5
done

echo "No files are in use in $DIRECTORY. Exiting."

# Clean up lock file on successful exit
rm -f "$LOCK_FILE"
