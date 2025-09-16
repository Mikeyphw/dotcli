#!/data/data/com.termux/files/usr/bin/bash

# Define the working directory
working_dir="/storage/emulated/0/Pictures/.tmp"
# Output file
output_file="merged_url_info.json"

# Initialize an empty JSON object
echo "{}" > "$output_file"

# Loop through all JSON files starting with "url_info"
for json_file in "$working_dir"/url_info*.json; do
    # Check if the file exists
    if [[ -f "$json_file" ]]; then
        # Merge the current JSON file into the output file
        jq -s '.[0] * .[1]' "$output_file" "$json_file" > temp.json && mv temp.json "$working_dir/$output_file"
    fi
done

echo "Merged JSON saved to $output_file"
