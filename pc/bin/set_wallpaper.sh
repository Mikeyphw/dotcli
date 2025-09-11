#!/bin/bash

# Define the URL to fetch the JSON
JSON_URL="https://www.bing.com/HPImageArchive.aspx?format=js&idx=0&n=1&mkt=en-US"

# Define the download directory
DOWNLOAD_DIR="/home/mike/Pictures/wallpaper"
mkdir -p "$DOWNLOAD_DIR"

# Fetch the JSON and extract the wallpaper URL
WALLPAPER_URL=$(curl -s "$JSON_URL" | jq -r '.images[0].url')
FULL_WALLPAPER_URL="https://www.bing.com$WALLPAPER_URL"

# Download the wallpaper
curl -o "$DOWNLOAD_DIR/wallpaper.jpg" "$FULL_WALLPAPER_URL"
