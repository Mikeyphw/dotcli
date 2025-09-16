#!/bin/bash

# Check if we have the required number of arguments
if [ "$#" -ne 2 ]; then
    echo "Usage: $0 <url> <key>"
    exit 1
fi

url=$(/data/data/com.termux/files/home/.termux/tasker/wallpaper-functions/encode-url.sh $1)
key=$2

# Check if the URL exists in excluded.txt
if [ -f "/data/local/tmp/reddit-wallpapers/excluded.txt" ]; then
    if grep -q "$url" "/data/local/tmp/reddit-wallpapers/excluded.txt"; then
        echo "false"
        exit 0
    fi
fi

# Check if the URL exists in last-wallpapers.txt
if [ -f "/data/local/tmp/reddit-wallpapers/last-wallpapers.txt" ]; then
    if grep -q "$url" "/data/local/tmp/reddit-wallpapers/excluded.txt"; then
        echo "false"
        exit 0
    fi
fi
# If we get here, the URL wasn't found in either file
echo "true"