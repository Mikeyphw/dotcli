#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
inputFolderPath="${1:-}"
inputPaths="${2:-}"
createBackup="${3:-false}"
[[ -n "$inputFolderPath" && -n "$inputPaths" ]] || { echo "Usage: $0 inputFolderPath newline_delimited_absolute_paths [createBackup]" >&2; exit 1; }
inputFolderPath="${inputFolderPath%/}"
mkdir -p "$inputFolderPath"
zipName=$(basename -- "$inputFolderPath")
zipFilePath="$inputFolderPath/${zipName}.zip"
mapfile -t pathsArray <<< "$inputPaths"
(( ${#pathsArray[@]} > 0 )) || { echo "No input paths supplied" >&2; exit 1; }
for p in "${pathsArray[@]}"; do [[ -e "$p" ]] || { echo "Path does not exist: $p" >&2; exit 2; }; done
staged=$(mktemp "$inputFolderPath/.${zipName}.XXXXXX.zip")
trap 'rm -f -- "$staged"' EXIT
zip -q -r "$staged" -- "${pathsArray[@]}"
unzip -tq "$staged" >/dev/null
if [[ -f "$zipFilePath" && "$createBackup" == true ]]; then
  backupFilePath="${zipFilePath}.bak.$(date +%Y%m%d_%H%M%S)_$$"
  cp -p -- "$zipFilePath" "$backupFilePath"
  echo "Backup of existing zip file created at: $backupFilePath"
fi
mv -f -- "$staged" "$zipFilePath"
trap - EXIT
echo "Zip file created at: $zipFilePath"
