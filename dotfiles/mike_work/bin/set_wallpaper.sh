#!/usr/bin/env bash
set -euo pipefail
JSON_URL="https://www.bing.com/HPImageArchive.aspx?format=js&idx=0&n=1&mkt=en-US"
DOWNLOAD_DIR="${WALLPAPER_DIR:-$HOME/Pictures/wallpaper}"
FINAL="$DOWNLOAD_DIR/wallpaper.jpg"
mkdir -p "$DOWNLOAD_DIR"
json=$(curl -fLsS --connect-timeout 10 --max-time 30 "$JSON_URL")
wallpaper_path=$(jq -er '.images[0].url | select(type=="string" and startswith("/"))' <<<"$json")
url="https://www.bing.com${wallpaper_path}"
tmp=$(mktemp "$DOWNLOAD_DIR/.wallpaper.XXXXXX")
cleanup() { rm -f -- "$tmp"; }
trap cleanup EXIT INT TERM
curl -fLsS --connect-timeout 10 --max-time 90 -o "$tmp" "$url"
mime=$(file -b --mime-type -- "$tmp")
case "$mime" in image/jpeg|image/png|image/webp) ;; *) echo "Refusing non-image wallpaper payload: $mime" >&2; exit 65 ;; esac
[[ -s "$tmp" ]] || { echo "Wallpaper payload is empty" >&2; exit 65; }
mv -f -- "$tmp" "$FINAL"
trap - EXIT INT TERM
printf '%s\n' "$FINAL"
