#!/data/data/com.termux/files/usr/bin/bash

# Usage:
# ./create_zip_from_paths.sh /path/to/folder "newline
# delimited
# absolute
# filepaths" [true|false]

inputFolderPath="$1"
inputPaths="$2"
createBackup="${3:-false}"  # Default to false if not provided

if [[ -z "$inputFolderPath" || -z "$inputPaths" ]]; then
  echo "Usage: $0 inputFolderPath newline_delimited_absolute_paths [createBackup]"
  exit 1
fi

# Normalize inputFolderPath - remove trailing slash
inputFolderPath="${inputFolderPath%/}"

# Get the base name for zip file
zipName="$(basename "$inputFolderPath")"
zipFilePath="${inputFolderPath}/${zipName}.zip"  # Create zip in the specified folder

# Convert newline-delimited inputPaths to array
IFS=$'\n' read -r -d '' -a pathsArray <<< "${inputPaths}$'\0'"

# Check that files exist (optional)
for filePath in "${pathsArray[@]}"; do
  if [[ ! -e "$filePath" ]]; then
    echo "Warning: Path does not exist: $filePath"
  fi
done

# Create the directory structure if it does not exist
mkdir -p "$inputFolderPath"

# Check if the zip file already exists and create a backup if needed
if [[ -f "$zipFilePath" && "$createBackup" == "true" ]]; then
  backupFilePath="${zipFilePath}.bak"
  mv "$zipFilePath" "$backupFilePath"
  echo "Backup of existing zip file created at: $backupFilePath"
fi

# Change directory to inputFolderPath to create zip there
cd "$inputFolderPath" || { echo "Cannot cd to $inputFolderPath"; exit 2; }

# Run zip with absolute file paths, including hidden files
zip -r "${zipName}.zip" "${pathsArray[@]}" .[^.]*

if [[ $? -eq 0 ]]; then
  echo "Zip file created at: $zipFilePath"
else
  echo "Failed to create zip file"
  exit 3
fi