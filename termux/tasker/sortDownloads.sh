#!/bin/bash

FILE="$1"
DEST_DIR="/sdcard/Download"
WAIT_JSON="/sdcard/waitingFiles.json"
MAX_RETRIES=5
RETRY_DELAY=5

# ✅ Validate input
if [ -z "$FILE" ]; then
    exit 1
fi

# 🧠 Ensure JSON file exists
if [ ! -f "$WAIT_JSON" ]; then
    echo "{}" > "$WAIT_JSON"
fi

# ❌ If file doesn't exist, check and remove from waitingFiles.json
if [ ! -e "$FILE" ] || [ ! -f "$FILE" ]; then
    if jq -e --arg path "$FILE" '.[$path]' "$WAIT_JSON" >/dev/null; then
        jq --arg path "$FILE" 'del(.[$path])' "$WAIT_JSON" > /tmp/wait.json && mv /tmp/wait.json "$WAIT_JSON"
    fi
    exit 1
fi

# ⏳ Check if file is in use with retry logic
RETRY_COUNT=0
while lsof "$FILE" &>/dev/null; do
    sleep "$RETRY_DELAY"
    RETRY_COUNT=$((RETRY_COUNT + 1))

    # 🔁 Update JSON tracker
    if jq -e --arg path "$FILE" '.[$path]' "$WAIT_JSON" >/dev/null; then
        jq --arg path "$FILE" '.[$path] += 1' "$WAIT_JSON" > /tmp/wait.json && mv /tmp/wait.json "$WAIT_JSON"
    else
        jq --arg path "$FILE" '. + {($path): 1}' "$WAIT_JSON" > /tmp/wait.json && mv /tmp/wait.json "$WAIT_JSON"
    fi

    # 🚫 If max retries reached, notify, clean up, and exit with error
    CURRENT_RETRIES=$(jq --arg path "$FILE" '.[$path]' "$WAIT_JSON")
    if [ "$CURRENT_RETRIES" -ge "$MAX_RETRIES" ]; then
        jq --arg path "$FILE" 'del(.[$path])' "$WAIT_JSON" > /tmp/wait.json && mv /tmp/wait.json "$WAIT_JSON"
        termux-notification --title "File Skipped" --content "$FILE was skipped after $MAX_RETRIES failed attempts."
        echo "waiting"
        exit 1
    fi
done

# 🔍 Extract extension and base name
BASENAME=$(basename "$FILE")
EXT="${BASENAME##*.}"
NAME="${BASENAME%.*}"
EXT_LOWER=$(echo "$EXT" | tr '[:upper:]' '[:lower:]')

# 📁 Determine target folder
case "$EXT_LOWER" in
    pdf|doc|docx|txt|odt|xls|xlsx|ppt|pptx) TARGET="Documents" ;;
    zip|rar|tar|gz|7z|bz2|xz) TARGET="Compressed" ;;
    jpg|jpeg|png|gif|bmp|webp|tiff) TARGET="Images" ;;
    mp4|mkv|avi|mov|flv|wmv|webm) TARGET="Videos" ;;
    exe|apk|msi|deb|rpm) TARGET="Programs" ;;
    c|cpp|py|java|js|ts|html|css|go|rb|php|sh) TARGET="Code" ;;
    mp3|wav|flac|aac|ogg|m4a) TARGET="Music" ;;
    *) TARGET="Others" ;;
esac

# 🛠️ Create target directory
mkdir -p "$DEST_DIR/$TARGET"
DEST_PATH="$DEST_DIR/$TARGET/$BASENAME"
FINAL_NAME="$NAME"

# 🔁 Handle overwrite
if [ -e "$DEST_PATH" ]; then
    termux-dialog -t "File already exists" -i "Overwrite, Cancel, or Rename?" > /tmp/dialog.json
    CHOICE=$(jq -r '.text' /tmp/dialog.json)

    case "$CHOICE" in
        Overwrite)
            mv -f "$FILE" "$DEST_PATH"
            ;;
        Cancel)
            exit 0
            ;;
        Rename)
            COUNT=1
            while [ -e "$DEST_DIR/$TARGET/${NAME} ($COUNT).$EXT" ]; do
                COUNT=$((COUNT + 1))
            done
            FINAL_NAME="${NAME} ($COUNT)"
            DEST_PATH="$DEST_DIR/$TARGET/$FINAL_NAME.$EXT"
            mv "$FILE" "$DEST_PATH"
            ;;
        *)
            exit 1
            ;;
    esac
else
    mv "$FILE" "$DEST_PATH"
fi

# 🧹 Clean up JSON if file was previously tracked
if jq -e --arg path "$FILE" '.[$path]' "$WAIT_JSON" >/dev/null; then
    jq --arg path "$FILE" 'del(.[$path])' "$WAIT_JSON" > /tmp/wait.json && mv /tmp/wait.json "$WAIT_JSON"
fi

# 🧾 Output JSON summary
echo "{\"Filename\":\"$FINAL_NAME\",\"Extension\":\"$EXT_LOWER\",\"Folder\":\"Download/$TARGET\"}"
