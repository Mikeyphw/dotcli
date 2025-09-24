#!/bin/bash

# Check if required arguments are provided
if [ "$#" -ne 1 ]; then
    echo "Usage: $0 <url>"
    exit 1
fi

url=$(/data/data/com.termux/files/home/.termux/tasker/wallpaper-functions/encode-url.sh "$1")
text_file="/data/local/tmp/reddit-wallpapers/last-wallpapers.txt"

# Create directory if it doesn't exist
mkdir -p "$(dirname "$text_file")"

# Check if text file exists, create empty one if not
if [ ! -f "$text_file" ]; then
    echo "" > "$text_file"
fi

# Read current URLs from the text file
current_value=$(cat "$text_file")

# Process the value - split by comma, remove empty elements, and trim whitespace
IFS=',' read -ra urls <<< "$current_value"
filtered_urls=()
for url_item in "${urls[@]}"; do
    trimmed=$(echo "$url_item" | xargs)  # Trim whitespace
    if [ -n "$trimmed" ]; then
        filtered_urls+=("$trimmed")
    fi
done

# Add new URL and maintain maximum of 3 URLs
new_urls=("$url")
for ((i=0; i<8 && i<${#filtered_urls[@]}; i++)); do
    new_urls+=("${filtered_urls[$i]}")
done

# Join the URLs back into a comma-delimited string
new_value=$(IFS=','; echo "${new_urls[*]}")

# Update the text file with the new value
echo "$new_value" > "$text_file"

echo "Updated last-wallpapers.txt with new URL: $new_value"