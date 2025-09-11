#!/data/data/com.termux/files/usr/bin/bash

# Check if the Python script is provided
if [ "$#" -lt 1 ]; then
    echo "Usage: $0 <python_script> [args...]"
    exit 1
fi

# Get the Python script from the first argument
PYTHON_SCRIPT="$HOME/storage/shared/.termux/.local/bin/$1"

# Shift the arguments so that $@ contains only the arguments for the Python script
shift

# Run the Python script with the remaining arguments
python3 "$PYTHON_SCRIPT" "$@"