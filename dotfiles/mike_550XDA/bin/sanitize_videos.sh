#!/usr/bin/env python3
# clean_filenames.py (Updated to Handle Dots in Suffixes)
# Python script to clean extraneous parts from video filenames (e.g., site attributions, paths, duplicate extensions).
# Focuses on .mp4 files (common in the provided list; extend VIDEO_EXTS if needed).
# Usage: python clean_filenames.py [input_folder] [--dry-run] [--verbose]
#   - input_folder: Path to directory containing .mp4 files (default: current directory '.').
#   - --dry-run: Prints what would be renamed without actually doing it.
#   - --verbose: Extra output (shows cleaning steps for every file, even unchanged).
#   - Only processes files ending in .mp4 (ignores others).
#   - Cleans: Paths, site suffixes (e.g., " - Putinho...", " - Gay porn videos...", "| GayPornHDFreeGayPornHDFree",
#     "gay video on...", with flexible whitespace and now allowing dots in suffixes like ".com"), duplicates (.mp4.mp4),
#     artifacts (e.g., "trim.sh"), trailing spaces/dashes, and resolution suffixes (e.g., "_720p.mp4" -> ".mp4").
#   - Handles inconsistent whitespace around dashes/pipes/phrases and dots in site names (e.g., "JustTheGays.com").
#   - All patterns are case-insensitive and specific to avoid removing core title parts.
#   - Preserves core filename and single .mp4 extension; no dangling whitespace/dash before extension.
#   - Renames files in place within the input folder.

import os
import re
import glob
import argparse
import shutil
import sys
from pathlib import Path

def clean_name(original, verbose=False):
    """
    Clean a single filename using regex substitutions.
    Returns the cleaned name if different, else original.
    """
    name = original
    steps = []  # For verbose output

    # 1. Remove leading path/directory prefixes (e.g., "AnyDesk/")
    # Note: Since we work with basenames, this might not apply, but handle if full path passed
    if '/' in name:
        old_name = name
        name = re.sub(r'^[^/]+/', '', name)
        if verbose and name != old_name:
            steps.append(f"Step 1 (paths): {name}")

    # 2A. Remove " - Putinho" and following up until extension (flexible whitespace around dash; allows dots in suffix)
    # e.g., " - Putinho...", "-Putinho...", "  - Putinho...", " -Putinho - Vídeos Gays | Site.com.mp4"
    old_name = name
    name = re.sub(r'\s*-\s*Putinho.*\.mp4$', r'.mp4', name, flags=re.IGNORECASE)
    if verbose and name != old_name:
        steps.append(f"Step 2A (Putinho suffix): {name}")

    # 2B. Remove " - Gay porn videos" and following up until extension (flexible whitespace around dash; allows dots in suffix)
    # e.g., " - Gay porn videos...", "-Gay porn videos...", "  - Gay porn videos - Just the Gays | JustTheGays.com.mp4"
    # Covers the requested "- Gay porn videos" pattern and anything after until extension.
    old_name = name
    name = re.sub(r'\s*-\s*Gay porn videos.*\.mp4$', r'.mp4', name, flags=re.IGNORECASE)
    if verbose and name != old_name:
        steps.append(f"Step 2B (Gay porn videos suffix): {name}")

    # 2C. Remove other site suffixes (flexible whitespace around dash; expanded keyword list for fragments like "Put", "JustTheG")
    # Handles additional site descriptors like " - JustTheGays...", "-AllTheGays...", " - Put-01...", "-JustTheG-01...", etc.
    # Keyword list now includes fragments to catch incomplete sites without broad generics; allows dots in suffix.
    old_name = name
    name = re.sub(
        r'\s*-\s*(Put|JustTheG|JustTheGays|Gayteam|AllTheGays|BoyFriendTV|GayXnow|GayForFans|Sexo Gay|Porno Gay|Gay Amauter|Vídeos Gays).*?\s*[| \t]*.*\.mp4$',
        r'.mp4', name, flags=re.IGNORECASE
    )
    if verbose and name != old_name:
        steps.append(f"Step 2C (other site suffixes): {name}")

    # 2E. Remove "gay video on" and following up until extension (flexible leading whitespace; allows dots in suffix)
    # e.g., "gay video on Gayteam.mp4", "gay video on [anything].mp4", "  gay video on...", "-gay video on Site.com.mp4"
    # Covers the requested "gay video on" pattern and anything after until extension.
    old_name = name
    name = re.sub(r'\s*gay video on.*\.mp4$', r'.mp4', name, flags=re.IGNORECASE)
    if verbose and name != old_name:
        steps.append(f"Step 2E (gay video on): {name}")

    # 2G. Remove "| GayPornHDFreeGayPornHDFree" and following up until extension (flexible whitespace around pipe; allows dots in suffix)
    # e.g., "| GayPornHDFreeGayPornHDFree.mp4", " |GayPornHDFreeGayPornHDFree...", "  | GayPornHDFreeGayPornHDFree | Extra.com.mp4"
    # Covers the requested "| GayPornHDFreeGayPornHDFree" pattern and anything after until extension.
    old_name = name
    name = re.sub(r'\s*\|\s*GayPornHDFreeGayPornHDFree.*\.mp4$', r'.mp4', name, flags=re.IGNORECASE)
    if verbose and name != old_name:
        steps.append(f"Step 2G (GayPornHDFreeGayPornHDFree suffix): {name}")

    # 3. Fix duplicated/malformed extensions (e.g., ".mp4.mp4" -> ".mp4")
    old_name = name
    name = re.sub(r'(\.mp4)+$', r'.mp4', name, flags=re.IGNORECASE)
    if verbose and name != old_name:
        steps.append(f"Step 3 (extensions): {name}")

    # 4. Remove non-filename artifacts (e.g., full "trim.sh", "unknown ")
    old_name = name
    if re.match(r'^(trim\.sh|unknown[ ]?)', name):
        name = ""
        if verbose:
            steps.append("Step 4 (artifacts): Filtered out entirely")
    else:
        name = re.sub(r'^(trim\.sh|unknown[ ]?)', '', name)
        if verbose and name != old_name:
            steps.append(f"Step 4 (artifacts): {name}")

    # 5. Trim trailing whitespace/dashes before .mp4 or end (no dangling before extension)
    # Enhanced to handle multiple types of whitespace (spaces, tabs, etc.)
    old_name = name
    name = re.sub(r'[ \t\-\s]+(\.mp4|$)', r'\1', name)
    if verbose and name != old_name:
        steps.append(f"Step 5 (trim): {name}")

    # 6. Remove resolution suffixes like "_720p.mp4", "_1080p.mp4", etc. (general: _\d+p.mp4)
    old_name = name
    name = re.sub(r'(_\d+p)\.mp4$', r'.mp4', name, flags=re.IGNORECASE)
    if verbose and name != old_name:
        steps.append(f"Step 6 (resolution): {name}")

    # Final strip of leading/trailing whitespace (more robust with \s)
    old_name = name
    name = re.sub(r'^\s+|\s+$', '', name)
    if name.lower().endswith('.mp4'):
        name = name[:-4] + '.mp4'
    if verbose and name != old_name:
        steps.append(f"Final cleaned: {name}")

    # Verbose output
    if verbose:
        print(f"  Cleaning steps for: {original}")
        for step in steps:
            print(f"    {step}")

    # If name is empty or same as original (after cleaning), return original
    if not name or name == original:
        return original
    return name

def main():
    parser = argparse.ArgumentParser(description="Clean extraneous parts from .mp4 filenames in a folder.")
    parser.add_argument('input_folder', nargs='?', default='.', help="Path to directory containing .mp4 files (default: current directory)")
    parser.add_argument('--dry-run', action='store_true', help="Print what would be renamed without actually doing it.")
    parser.add_argument('--verbose', action='store_true', help="Extra output: shows cleaning steps for every file.")
    args = parser.parse_args()

    input_folder = Path(args.input_folder).resolve()
    if not input_folder.is_dir():
        print(f"Error: '{input_folder}' is not a valid directory.", file=sys.stderr)
        return 1

    # Process the intended extension case-insensitively.
    files = [str(path) for path in input_folder.iterdir() if path.is_file() and path.suffix.lower() == '.mp4']
    if not files:
        print(f"No .mp4 files found in '{input_folder}'.", file=sys.stderr)
        return 0

    if args.verbose:
        print(f"Processing {len(files)} files in '{input_folder}'...")

    renamed_count = 0
    processed_count = 0

    for file_path in files:
        processed_count += 1
        file_name = os.path.basename(file_path)

        # Skip if not ending in .mp4 (safety, though glob ensures it)
        if not file_name.lower().endswith('.mp4'):
            print(f"Skipping non-.mp4 file: {file_name}", file=sys.stderr)
            continue

        # Clean the basename (we rename basenames, keep dir the same)
        new_name = clean_name(file_name, verbose=args.verbose)

        # Only act if changed and new_name is valid
        if new_name != file_name and new_name and new_name.lower().endswith('.mp4'):
            new_path = os.path.join(input_folder, new_name)

            if args.dry_run:
                print(f"Would rename: '{file_name}' -> '{new_name}'")
            else:
                # Check for conflicts (new_path already exists)
                if os.path.exists(new_path):
                    print(f"Cannot rename: '{new_name}' already exists (skipping '{file_name}').", file=sys.stderr)
                    continue
                if args.verbose:
                    print(f"Renaming: '{file_name}' -> '{new_name}'")
                shutil.move(file_path, new_path)
                print(f"Renamed: '{file_name}' -> '{new_name}'")  # Verbose-like output

            renamed_count += 1
        else:
            if args.dry_run or args.verbose:
                print(f"No change: '{file_name}' -> '{new_name}'")

    if args.dry_run:
        print(f"Dry run complete. Processed {processed_count} files; would rename {renamed_count}.")
    else:
        print(f"Renaming complete. Processed {processed_count} files; renamed {renamed_count}.")

    return 0

if __name__ == '__main__':
    sys.exit(main())