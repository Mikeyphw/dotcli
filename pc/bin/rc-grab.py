import subprocess
import argparse
import os
import sys
from tqdm import tqdm  # pip install tqdm

# ANSI colors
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
        files = [line.split(maxsplit=1)[1] for line in lines if line]
        return files[:limit]
    except subprocess.CalledProcessError as e:
        print(f"{RED}Error listing files: {e.stderr}{RESET}")
        sys.exit(1)

def move_file(remote, file, destination, flags):
    print(f"{YELLOW}➡ Now moving:{RESET} {file}")
    cmd = ["rclone", "move", f"{remote}:{file}", destination] + flags
    try:
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print(f"{GREEN}✔ Done:{RESET} {file}")
        return True
    except subprocess.CalledProcessError:
        print(f"{RED}✖ Failed to move:{RESET} {file}")
        return False

def main():
    parser = argparse.ArgumentParser(
        description="Move files from rclone remote with optional flags"
    )
    parser.add_argument("remote", help="Name of the rclone remote")
    parser.add_argument("filter", help="File pattern to match (e.g., '*.mp4')")
    parser.add_argument("destination", help="Local directory to move files into")
    parser.add_argument("limit", type=int, help="Number of files to move")
    parser.add_argument("--dry-run", action="store_true", help="Simulate the move")
    parser.add_argument("--ignore-existing", action="store_true", help="Skip existing files")
    parser.add_argument("--progress", action="store_true", help="Show rclone's progress output")

    args = parser.parse_args()
    print_banner()

    os.makedirs(args.destination, exist_ok=True)
    print(f"{BLUE}📁 Destination:{RESET} {args.destination}")

    flags = []
    if args.dry_run:
        flags.append("--dry-run")
    if args.ignore_existing:
        flags.append("--ignore-existing")
    if args.progress:
        flags.append("--progress")
    flags.append("--transfers=4")
    flags.append("--multi-thread-streams=4")
    flags.append("--tpslimit=10")
    flags.append("--tpslimit-burst=20")
    flags.append("--timeout=1m")
    flags.append("--bwlimit=off")
    flags.append("--retries=5")

    print(f"{CYAN}🔍 Listing files from remote:{RESET} {args.remote}")
    files = list_files(args.remote, args.filter, args.limit)

    if not files:
        print(f"{RED}No matching files found.{RESET}")
        sys.exit(0)

    print(f"{MAGENTA}🚚 Starting transfer of {len(files)} file(s)...{RESET}")
    for file in tqdm(files, desc="Progress", unit="file", colour="green"):
        move_file(args.remote, file, args.destination, flags)

if __name__ == "__main__":
    main()
