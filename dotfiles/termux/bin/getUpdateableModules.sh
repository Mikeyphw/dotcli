#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

# Directory containing modules
MODULES_DIR="/data/adb/modules"
OUTPUT_FILE="/data/local/tmp/moduleUpdates/updateableModules.txt"
DEST_DIR="/data/local/tmp/moduleUpdates"

mkdir -p -- "$DEST_DIR"

# Initialize an empty array to hold eligible folder names
updateable_modules=()

# Function to convert module.prop content to JSON
convert_to_json() {
    local input_file="$1"
    local output_file="$2"

    local tmp="${output_file}.tmp.$$"
    trap 'rm -f -- "$tmp"' RETURN
    echo "{" > "$tmp"
    # Read each line, skip empty lines, skip lines not containing =
    # Escape quotes inside values if needed
    local first=true
    while IFS= read -r line || [ -n "$line" ]; do
        # Ignore empty lines and lines without '='
        [[ -z "$line" || "$line" != *"="* ]] && continue

        # Separate key and value on first =
        key="${line%%=*}"
        value="${line#*=}"

        # Escape backslash and double quotes in value
        esc_value="${value//\\/\\\\}"
        esc_value="${esc_value//\"/\\\"}"

        if $first; then
            first=false
        else
            echo "," >> "$tmp"
        fi
        echo "  \"$key\": \"$esc_value\"" >> "$tmp"
    done < "$input_file"
    echo "" >> "$tmp"
    echo "}" >> "$tmp"
    mv -f -- "$tmp" "$output_file"
    trap - RETURN
}

# Loop through each item in the modules directory
for module_dir in "$MODULES_DIR"/*; do
    if [ -d "$module_dir" ]; then
        module_prop="$module_dir/module.prop"
        if [ -f "$module_prop" ]; then
            # Check if updateJson key exists in module.prop (case insensitive check?)
            if grep -qi '^updateJson=' "$module_prop"; then
                # Extract the folder name from the path
                folder_name=$(basename "$module_dir")
                updateable_modules+=("$folder_name")
                
                # Convert and write JSON content
                convert_to_json "$module_prop" "$DEST_DIR/$folder_name.json"
            fi
        fi
    fi
done

# Join the array elements with commas
output_string=$(IFS=, ; echo "${updateable_modules[*]}")

# Reconcile stale per-module JSON files owned by this operation.
for json_file in "$DEST_DIR"/*.json; do
    [ -e "$json_file" ] || continue
    name=$(basename "$json_file" .json)
    keep=false
    for module in "${updateable_modules[@]}"; do
        [ "$module" = "$name" ] && { keep=true; break; }
    done
    $keep || rm -f -- "$json_file"
done

# Write the result to the output file
tmp_output="${OUTPUT_FILE}.tmp.$$"
printf '%s\n' "$output_string" > "$tmp_output"
mv -f -- "$tmp_output" "$OUTPUT_FILE"

echo "Comma-delimited updateable module folder names written to $OUTPUT_FILE"
echo "Converted module.prop files to JSON and saved to $DEST_DIR."
