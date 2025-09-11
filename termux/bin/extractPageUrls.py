import json
import os
import re
import sys

# Define variables
input_file = "/storage/emulated/0/Pictures/.tmp/currentPage.json"
output_file = "/storage/emulated/0/Pictures/.tmp/url_info.json"

# Check if the regex pattern and ignore_link_flair are provided as arguments
if len(sys.argv) < 2 or len(sys.argv) > 3:
    print("Usage: python filter_and_merge.py <regex_pattern> [ignore_link_flair]")
    print("Set 'ignore_link_flair' to 'true' to skip the link_flair_text check.")
    sys.exit(1)

# Read regex pattern from the first argument
regex_pattern = sys.argv[1]
ignore_link_flair = sys.argv[2].lower() == 'true' if len(sys.argv) > 2 else False

# Load existing data from output file if it exists, else start with empty dict
existing_entries = {}
if os.path.isfile(output_file):
    try:
        with open(output_file, 'r') as f:
            existing_entries = json.load(f)
        print("Existing entries before merging:", existing_entries)
    except json.JSONDecodeError as e:
        print(f"Warning: Invalid JSON in existing output file {output_file}. Starting fresh. Exception: {e}")

# Check if the input JSON is valid and load it
try:
    with open(input_file, 'r') as f:
        input_data = json.load(f)
    print("Input JSON is valid.")
    print("Input JSON structure:", json.dumps(input_data, indent=4))
except json.JSONDecodeError as e:
    print(f"Error: Invalid JSON in {input_file}. Exception: {e}")
    sys.exit(1)

print("Processing JSON data...")
new_entries = {}

for child in input_data.get('data', {}).get('children', []):
    data = child.get('data', {})
    link_flair_text = data.get('link_flair_text')
    url_overridden_by_dest = data.get('url_overridden_by_dest')
    title = data.get('title')

    if not url_overridden_by_dest or not title:
        continue

    # Decode any unicode characters in the title
    title = title.encode('utf-8').decode('unicode_escape')

    # Only consider URLs starting with 'https://i.redd.it' or containing '/gallery/'
    if not (url_overridden_by_dest.startswith('https://i.redd.it') or '/gallery/' in url_overridden_by_dest):
        continue

    # Check the link_flair_text condition
    if ignore_link_flair or (isinstance(link_flair_text, str) and re.search(regex_pattern, link_flair_text)):
        new_entries[url_overridden_by_dest] = title

# After processing new entries
print("New entries found:", new_entries)

# Merge existing entries with new entries; new entries overwrite if keys clash
merged_entries = existing_entries.copy()
merged_entries.update(new_entries)
print("Merged entries:", merged_entries)

if merged_entries:
    try:
        with open(output_file, 'w') as f:
            json.dump(merged_entries, f, indent=4)
        print(f"Updated output file: {output_file}")
        
        # Confirming the write operation
        with open(output_file, 'r') as f:
            written_data = json.load(f)
        print("Data written to output file:", written_data)
        
    except IOError as e:
        print(f"Error writing to output file {output_file}: {e}")
else:
    print("No valid entries found to write.")

print("Processing complete.")
