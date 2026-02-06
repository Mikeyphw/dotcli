#!/data/data/com.termux/files/usr/bin/bash

# Input JSON file
input_file="/storage/emulated/0/Pictures/.tmp/url_info.json"
# Temporary file for processing
temp_file=$(mktemp)

# Check for input parameters
if [ "$#" -ne 2 ]; then
    echo "Usage: $0 <flair_ignored (true/false)> <remove_fanart (true/false)>"
    exit 1
fi

# Boolean flags from input parameters
flair_ignored="$1"
remove_fanart="$2"

# Function to filter JSON based on the flags
filter_json() {
    jq --arg flair_ignored "$flair_ignored" --arg remove_fanart "$remove_fanart" '
    to_entries | 
    map(select(
        ($flair_ignored == "true" and (
            (.value | test("cover|variant|by"; "i")) or 
            (.value | test("#[0-9]+"; "i"))
        ) or 
        ($remove_fanart == "true" and 
            (.value | test("fan art|fanart"; "i") | not)
        )
    )) | 
    from_entries
    ' "$1" > "$temp_file"
}

# Call the filter function
filter_json "$input_file"

# Check if the temporary file is empty
if [ ! -s "$temp_file" ]; then
    echo "No entries matched the filtering criteria."
    rm "$temp_file"  # Remove the empty temp file
    exit 0
fi

# Overwrite the original file with the filtered content
mv "$temp_file" "$input_file"

echo "Filtering complete. The output file has been updated."