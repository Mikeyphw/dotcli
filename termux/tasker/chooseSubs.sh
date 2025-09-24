#!/data/data/com.termux/files/usr/bin/bash

# Check if exactly 2 arguments are provided
if [ "$#" -ne 2 ]; then
    echo "Usage: $0 \"sub1,sub2,...\" number_to_choose" >&2
    exit 1
fi

input_subs=$1
num_to_choose=$2
last_subs_file="/storage/emulated/0/Pictures/.tmp/last_subs.txt"
original_subs_file="/data/local/tmp/last_subs.txt"

# Create directory and file if they don't exist
mkdir -p "$(dirname "$original_subs_file")"
touch "$original_subs_file"
sudo -p cp "$original_subs_file" "$last_subs_file"

# Split input subreddits into array
IFS=',' read -r -a subreddits <<< "$input_subs"

# Read and filter the last used subs
last_used_subs=$(cat "$last_subs_file")
IFS=',' read -r -a last_used <<< "$last_used_subs"

# Filter out subs that aren't in our current input
filtered_used=()
for sub in "${last_used[@]}"; do
    if [[ " ${subreddits[*]} " =~ " $sub " ]]; then
        filtered_used+=("$sub")
    fi
done

# Check if we need to clear the file (all subs were used)
if [ ${#filtered_used[@]} -eq ${#subreddits[@]} ]; then
    > "$last_subs_file"
    filtered_used=()
fi

# Create pool of available subreddits (excluding recently used ones when possible)
available_subs=()
for sub in "${subreddits[@]}"; do
    if [[ ! " ${filtered_used[*]} " =~ " $sub " ]]; then
        available_subs+=("$sub")
    fi
done

# If all subs have been used recently, reset the pool
if [ ${#available_subs[@]} -eq 0 ]; then
    available_subs=("${subreddits[@]}")
fi

# Select random subreddits
chosen_subs=()
for ((i=0; i<num_to_choose; i++)); do
    # Get random index from available subs
    rand_idx=$((RANDOM % ${#available_subs[@]}))
    chosen_sub="${available_subs[$rand_idx]}"
    chosen_subs+=("$chosen_sub")
    
    # Remove chosen sub from available if it would leave us with options
    if [ ${#available_subs[@]} -gt 1 ]; then
        available_subs=("${available_subs[@]:0:$rand_idx}" "${available_subs[@]:$((rand_idx + 1))}")
    fi
done

# Update the last subs file with our chosen subs
updated_subs="$(IFS=','; echo "${chosen_subs[*]}")"
echo "$updated_subs"

# Write back to the file
if [ -n "$updated_subs" ]; then
    if [ -s "$last_subs_file" ]; then
        # File has content, append
        existing_content=$(cat "$last_subs_file")
        echo "$existing_content,$updated_subs" > "$last_subs_file"
    else
        # Empty file, just write the new subs
        echo "$updated_subs" > "$last_subs_file"
    fi
fi

sudo -p mv "$last_subs_file" "$original_subs_file"
