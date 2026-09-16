#!/bin/bash
# Script to open archive file with 7zip under Wine, converting Unix path to Windows path

# Check if argument is given
if [ -z "$1" ]; then
  echo "Usage: $0 <archive-file>"
  exit 1
fi

# Convert Unix path to Windows path for Wine
winpath=$(winepath -w "$1")

# Run 7zip file manager with the Windows path
wine "C:\\Program Files\\7-Zip\\7zFM.exe" "$winpath"

