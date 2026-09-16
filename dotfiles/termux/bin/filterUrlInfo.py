#!/usr/bin/env python3
import json
import re
import os
import sys

def atomic_dump(path, data):
    import tempfile
    directory = os.path.dirname(os.path.abspath(path)) or "."
    fd, tmp = tempfile.mkstemp(prefix="." + os.path.basename(path) + ".", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=4, ensure_ascii=False)
            handle.write("\n"); handle.flush(); os.fsync(handle.fileno())
        os.replace(tmp, path)
    except Exception:
        try: os.unlink(tmp)
        except FileNotFoundError: pass
        raise

def str_to_bool(s: str) -> bool:
    """
    Convert string to boolean.
    Accepts "true" or "false" (case insensitive).
    Raises ValueError on invalid input.
    """
    if s.lower() == "true":
        return True
    elif s.lower() == "false":
        return False
    else:
        raise ValueError(f"Invalid boolean value '{s}'. Please use 'true' or 'false'.")

def filter_titles(data, ignored_flair, remove_fanart):
    filtered_data = {}
    
    for url, title in data.items():
        title_lower = title.lower()
        
        # Always exclude titles containing "by me" or "cosplay" if remove_fanart is true
        if remove_fanart and ("by me" in title_lower or "cosplay" in title_lower):
            continue
        
        if ignored_flair:
            # Allowed titles must contain at least one: "cover", "variant", "by" (whole words), or #number
            if (re.search(r'\b(cover|variant|by)\b', title_lower) or 
                re.search(r'#\d+', title_lower)):
                filtered_data[url] = title
                continue
            # Title does not meet criteria, exclude
        else:
            # Include all titles if ignored_flair is false and remove_fanart didn't exclude
            filtered_data[url] = title

    return filtered_data

def main():
    if len(sys.argv) != 4:
        print("Usage: python filter_json.py <output_filename.json> <ignoredFlair:true|false> <remove_fanart:true|false>")
        sys.exit(1)
    
    output_filename = sys.argv[1]
    if os.path.basename(output_filename) != output_filename or output_filename in {"", ".", ".."}:
        print("Error: output filename must be a single filename, not a path.")
        sys.exit(1)
    try:
        ignored_flair = str_to_bool(sys.argv[2])
        remove_fanart = str_to_bool(sys.argv[3])
    except ValueError as e:
        print(e)
        print("Usage: python filter_json.py <output_filename.json> <ignoredFlair:true|false> <remove_fanart:true|false>")
        sys.exit(1)

    input_file_path = '/storage/emulated/0/Pictures/.tmp/url_info.json'
    output_dir = os.path.dirname(input_file_path)
    output_file_path = os.path.join(output_dir, output_filename)

    if not os.path.exists(input_file_path):
        print(f"Error: The file {input_file_path} does not exist.")
        sys.exit(1)

    try:
        with open(input_file_path, 'r') as file:
            data = json.load(file)
    except json.JSONDecodeError as e:
        print(f"Error parsing JSON file: {e}")
        sys.exit(1)

    filtered_data = filter_titles(data, ignored_flair, remove_fanart)

    try:
        atomic_dump(output_file_path, filtered_data)
        print(f"Filtered JSON successfully saved to {output_file_path}")
    except Exception as e:
        print(f"Error writing output JSON file: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
