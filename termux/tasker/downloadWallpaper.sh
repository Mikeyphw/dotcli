#!/data/data/com.termux/files/usr/bin/bash

# Script to download an image from URL and convert it to 1080x1920 scaled & cropped image
# Usage: ./download_and_convert_image.sh <image_url> <output_name>
# Output will be saved as /storage/emulated/0/Pictures/<output_name>.jpg

set -e

# Check for required arguments
if [ "$#" -ne 2 ]; then
  echo "Usage: $0 <image_url> <output_name>"
  exit 1
fi

IMAGE_URL="$1"
OUTPUT_NAME="$2"
OUTPUT_DIR="/storage/emulated/0/Pictures"
OUTPUT_PATH="${OUTPUT_DIR}/${OUTPUT_NAME}.jpg"

# Create temporary input file
TMP_INPUT=$(mktemp --suffix=.img)

cleanup() {
  rm -f "$TMP_INPUT"
}
trap cleanup EXIT

echo "Downloading image from URL: $IMAGE_URL"
if ! curl -L -o "$TMP_INPUT" "$IMAGE_URL"; then
  echo "Failed to download image."
  exit 1
fi

echo "Converting image to 1080x1920 resolution..."
if ! magick "$TMP_INPUT" -resize 1080x1920^ -gravity center -extent 1080x1920 "$OUTPUT_PATH"; then
  echo "Image conversion failed."
  exit 1
fi

echo "Image converted and saved to: $OUTPUT_PATH"
