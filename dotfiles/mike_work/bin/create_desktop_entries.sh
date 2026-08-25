#!/usr/bin/env bash
set -euo pipefail
force=false
if [[ ${1:-} == --force ]]; then force=true; shift; fi
[[ $# -ge 1 ]] || { echo "Usage: $0 [--force] <file1> [file2 ...]" >&2; exit 1; }
appdir="$HOME/.local/share/applications"; mkdir -p "$appdir"
for filepath in "$@"; do
  [[ -f "$filepath" ]] || { echo "File not found: $filepath" >&2; continue; }
  filename=$(basename -- "$filepath"); name="${filename%.*}"; desktop_file="$appdir/${name}.desktop"
  if [[ -e "$desktop_file" && "$force" != true ]]; then echo "Refusing existing desktop entry: $desktop_file" >&2; continue; fi
  tmp=$(mktemp "$appdir/.${name}.desktop.XXXXXX")
  trap 'rm -f -- "$tmp"' RETURN
  { printf '%s\n' '[Desktop Entry]' "Name=$name" "Comment=Open $name" "Exec=runWithWine \"$filepath\" %f" "Icon=$filepath" "StartupWMClass=$name" 'Type=Application' 'Terminal=false' 'MimeType='; } >"$tmp"
  chmod +x "$tmp"; mv -f -- "$tmp" "$desktop_file"; trap - RETURN
  echo "Created: $desktop_file"
done
