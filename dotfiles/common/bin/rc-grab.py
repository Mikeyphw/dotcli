#!/usr/bin/env python3

import subprocess
import argparse
import os
import sys
from tqdm import tqdm  # pip install tqdm

# 🎨 ANSI colors
RED = "\033[91m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
BLUE = "\033[94m"
MAGENTA = "\033[95m"
CYAN = "\033[96m"
RESET = "\033[0m"

def print_banner():
    print(f"{CYAN}🔄 Rclone File Mover - Python Edition{RESET}")
    print(f"{MAGENTA}--------------------------------------{RESET}")

def list_files(remote, file_filter, limit):
    try:
        result = subprocess.run(
            ["rclone", "ls", f"{remote}:", "--include", file_filter],
            capture_output=True, text=True, check=True
        )
        lines = result.stdout.strip().split("\n")
        files = [line.split(maxsplit=1)[1] for line in lines if line and len(line.split(maxsplit=1)) == 2]
        return files[:limit]
    except subprocess.CalledProcessError as e:
        print(f"{RED}❌ Error listing files: {e.stderr.strip()}{RESET}")
        sys.exit(1)

def move_file(remote, file, destination, flags, *, dry_run=False):
    print(f"{YELLOW}➡ {'Would move' if dry_run else 'Moving'}:{RESET} {file}")
    cmd = ["rclone", "move", f"{remote}:{file}", destination] + flags
    try:
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print(f"{GREEN}✔ {'Dry-run OK' if dry_run else 'Moved'}:{RESET} {file}")
        return True
    except subprocess.CalledProcessError as e:
        print(f"{RED}✖ Failed to move:{RESET} {file}")
        return False

def main():
    parser = argparse.ArgumentParser(
        description="🔁 Move files from an rclone remote to a local directory"
    )
    parser.add_argument("remote", help="Name of the rclone remote (e.g. 'gdrive')")
    parser.add_argument("filter", help="File pattern to match (e.g. '*.mp4')")
    parser.add_argument("destination", help="Local directory to move files into")
    parser.add_argument("limit", type=int, help="Max number of files to move")
    parser.add_argument("--dry-run", action="store_true", help="Simulate the move without executing")
    parser.add_argument("--ignore-existing", action="store_true", help="Skip files that already exist")
    parser.add_argument("--progress", action="store_true", help="Show rclone's progress output")

    args = parser.parse_args()
    if args.limit < 0:
        parser.error("limit must be >= 0")
    print_banner()

    # Dry-run must not create destination state.
    if not args.dry_run:
        os.makedirs(args.destination, exist_ok=True)
    print(f"{BLUE}📁 Destination:{RESET} {args.destination}")

    # Build rclone flags
    flags = []
    if args.dry_run:
        flags.append("--dry-run")
    if args.ignore_existing:
        flags.append("--ignore-existing")
    if args.progress:
        flags.append("--progress")

    # Performance tuning
    flags += [
        "--transfers=4",
        "--multi-thread-streams=4",
        "--tpslimit=10",
        "--tpslimit-burst=20",
        "--timeout=1m",
        "--bwlimit=off",
        "--retries=5"
    ]

    print(f"{CYAN}🔍 Fetching file list from:{RESET} {args.remote}")
    files = list_files(args.remote, args.filter, args.limit)

    if not files:
        print(f"{RED}No matching files found.{RESET}")
        sys.exit(0)

    print(f"{MAGENTA}🚚 Starting transfer of {len(files)} file(s)...{RESET}")
    failures = 0
    for file in tqdm(files, desc="Progress", unit="file", colour="green"):
        if not move_file(args.remote, file, args.destination, flags, dry_run=args.dry_run):
            failures += 1

    if failures:
        print(f"{RED}Transfer incomplete: {failures} item(s) failed.{RESET}")
        return 1
    print(f"{GREEN}✅ {'Dry run complete' if args.dry_run else 'Transfer complete'}.{RESET}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
