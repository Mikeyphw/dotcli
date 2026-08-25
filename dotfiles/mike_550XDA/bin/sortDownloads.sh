#!/usr/bin/env bash
set -euo pipefail
DOWNLOADS_DIR="${DOWNLOADS_DIR:-$HOME/Downloads}"
cd "$DOWNLOADS_DIR" || exit 1
mkdir -p Videos Compressed Programs Documents SimsFiles Images Others
for file in *; do
  [[ -f "$file" && -s "$file" ]] || continue
  base_name="${file%.*}"
  [[ ! -f "${file}.part" && ! -f "${base_name}.part" ]] || continue
  ext="${file##*.}"
  case "${ext,,}" in
    mp4|mkv|avi|mov|wmv|flv|m4v|webm|mpeg|mpg|3gp|vob|rm|rmvb|ts) dir=Videos;;
    zip|tar|gz|bz2|rar|7z|xz|lz|iso) dir=Compressed;;
    deb|rpm|exe|msi|sh|apk) dir=Programs;;
    jpeg|jpg|png|gif|bmp|tiff|webp|svg|heic|raw|psd|eps|ico|avif) dir=Images;;
    package|world|sim) dir=SimsFiles;;
    pdf|doc|docx|ppt|pptx|txt|xls|xlsx) dir=Documents;;
    *) dir=Others;;
  esac
  dest="$dir/$file"
  if [[ -e "$dest" || -L "$dest" ]]; then
    printf 'sortDownloads: destination exists; leaving source in place: %s\n' "$dest" >&2
    continue
  fi
  mv -- "$file" "$dest"
done
