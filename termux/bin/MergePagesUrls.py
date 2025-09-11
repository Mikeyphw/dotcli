import os
import json

# Define the directory containing the JSON files
directory = '/storage/emulated/0/Pictures/.tmp'

# Initialize an empty dictionary to hold the merged data
merged_data = {}

# Iterate over all files in the specified directory
for filename in os.listdir(directory):
    # Check if the file starts with 'url_info' and ends with '.json'
    if filename.startswith('url_info') and filename.endswith('.json'):
        file_path = os.path.join(directory, filename)
        # Open and read the JSON file
        with open(file_path, 'r') as json_file:
            try:
                # Load the JSON data
                data = json.load(json_file)
                # Merge the data into the merged_data dictionary
                merged_data.update(data)
            except json.JSONDecodeError as e:
                print(f"Error decoding JSON from file {filename}: {e}")

# Define the output file path
output_file_path = os.path.join(directory, 'merged_url_info.json')

# Write the merged data to a new JSON file
with open(output_file_path, 'w') as output_file:
    json.dump(merged_data, output_file, indent=4)

print(f"Merged JSON data has been written to {output_file_path}")
