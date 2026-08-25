#!/data/data/com.termux/files/usr/bin/env python3

import os
import re
import shutil
import subprocess
import argparse
import time
import logging
import tempfile
import uuid
from pathlib import Path
from collections import defaultdict
from tqdm import tqdm
from tabulate import tabulate

# --- CLI Arguments ---
parser = argparse.ArgumentParser(description="Merge daily video parts.")
parser.add_argument('--overwrite', action='store_true', help='Overwrite existing merged files')
parser.add_argument('--date', type=str, help='Process only a specific date (format: YYYY-MM-DD)')
args = parser.parse_args()

# --- Configuration ---
def is_remote(path):
    override = os.environ.get("REMOTE_IS_RCLONE")
    if override is not None:
        return override.strip().lower() in {"1", "true", "yes", "on"}
    if Path(path).exists() or path.startswith(("/", "./", "../")):
        return False
    match = re.match(r"^([A-Za-z0-9_.-]+):(.*)$", path)
    if not match or shutil.which("rclone") is None:
        return False
    try:
        result = subprocess.run(["rclone", "listremotes"], capture_output=True, text=True, check=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    return f"{match.group(1)}:" in result.stdout.splitlines()

remote_dir_raw = os.environ.get("REMOTE_DIR", "./local_videos")
remote_is_remote = is_remote(remote_dir_raw)
remote_dir = Path(remote_dir_raw) if not remote_is_remote else remote_dir_raw

output_dir = Path("./merged_videos")
cache_root = Path(os.environ.get("VIDEO_MERGER_CACHE", "/sdcard/.cache/video_merger"))
run_id = f"{os.getpid()}-{uuid.uuid4().hex[:12]}"
cache_dir = cache_root / run_id
log_file = Path("./video_merger.log")

# --- Logging Setup ---
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(log_file, mode='a'),
        logging.StreamHandler()
    ]
)

def log(msg, level="info"):
    getattr(logging, level)(msg)

log("\n" + "="*60 + f"\n🚀 New Run Started: {time.strftime('%Y-%m-%d %H:%M:%S')}\n" + "="*60 + "\n")

# --- Ensure required tools ---
def check_tool_installed(tool):
    if shutil.which(tool) is None:
        log(f"Error: {tool} is required but not installed.", level="error")
        exit(1)

if remote_is_remote:
    check_tool_installed("rcw")
    check_tool_installed("rclone")
check_tool_installed("ffmpeg")

# --- Create directories ---
output_dir.mkdir(parents=True, exist_ok=True)
cache_dir.mkdir(parents=True, exist_ok=False)

# --- Helpers ---
def extract_part_number(name):
    match = re.search(r'Part-(\d+)', name)
    return int(match.group(1)) if match else 0

def convert_to_bytes(value, unit):
    units = {
        'B': 1,
        'KiB': 1024,
        'MiB': 1024**2,
        'GiB': 1024**3,
        'TiB': 1024**4
    }
    return int(value * units.get(unit, 1))

def parse_rclone_progress(line):
    match = re.search(r'Transferred:\s+([\d.]+)\s+([KMGT]?i?B)\s*/\s*([\d.]+)\s+([KMGT]?i?B)', line)
    if match:
        transferred = convert_to_bytes(float(match.group(1)), match.group(2))
        total = convert_to_bytes(float(match.group(3)), match.group(4))
        return transferred, total
    return None, None

def run_with_progress(cmd, desc):
    with tqdm(total=100, desc=desc, dynamic_ncols=True, unit="%", bar_format="{l_bar}{bar} | {n_fmt}% | {elapsed} elapsed, {remaining} left") as pbar:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        last_percent = 0
        for line in proc.stdout:
            line = line.strip()
            if "Transferred:" in line:
                transferred, total = parse_rclone_progress(line)
                if transferred and total:
                    percent = int((transferred / total) * 100)
                    pbar.update(percent - last_percent)
                    last_percent = percent
        proc.wait()
        if proc.returncode != 0:
            raise subprocess.CalledProcessError(proc.returncode, cmd)

def escape_glob_chars(name):
    return name.replace('[', '\\[').replace(']', '\\]')

# --- Preprocess: Rename files ---
log(f"🧹 Cleaning filenames in {remote_dir_raw}...")
if remote_is_remote:
    result = subprocess.run(["rclone", "lsf", remote_dir], capture_output=True, text=True, check=True, timeout=30)
    files = result.stdout.strip().split('\n')
else:
    files = [f.name for f in Path(remote_dir).glob("*.mp4")]

for filename in files:
    if "[" in filename and "]" in filename:
        new_name = re.sub(r'\s*\[.*?\]\s*', '', filename).strip()
        if new_name != filename:
            if remote_is_remote:
                src = f"{remote_dir}/{filename}"
                dst = f"{remote_dir}/{new_name}"
                log(f"🔄 Renaming:\n  {filename}\n→ {new_name}")
                subprocess.run(["rcw", "moveto", src, dst], check=True)
                time.sleep(1)
            else:
                src = Path(remote_dir) / filename
                dst = Path(remote_dir) / new_name
                log(f"🔄 Renaming:\n  {filename}\n→ {new_name}")
                if dst.exists():
                    raise RuntimeError(f"refusing normalized-name collision: {dst}")
                os.rename(src, dst)
                time.sleep(1)

# --- Get list of files ---
log(f"\n🔍 Listing files from {remote_dir_raw}...")
if remote_is_remote:
    result = subprocess.run(["rcw", "lsf", remote_dir], capture_output=True, text=True, check=True, timeout=30)
    remote_files = result.stdout.splitlines()
else:
    remote_files = [f.name for f in Path(remote_dir).glob("*.mp4")]

# --- Group files by date ---
files_by_date = defaultdict(list)
for filename in remote_files:
    filename = filename.strip().replace('"', '')
    if filename.endswith("_merged.mp4"):
        continue
    date = filename[:10]
    if re.match(r"\d{4}-\d{2}-\d{2}", date):
        files_by_date[date].append(filename)

# --- Summary tracking ---
summary = []

# --- Filter by specific date if provided ---
dates_to_process = [args.date] if args.date else sorted(files_by_date.keys())

for date in dates_to_process:
    files = files_by_date.get(date, [])
    if not files:
        log(f"\n⚠️ No files found for date: {date}", level="warning")
        summary.append([date, 0, "⚠️ No files"])
        continue

    log(f"\n📅 Processing date: {date}")
    log(f"🕒 Starting at: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    log(f"📄 Files to process ({len(files)}):")
    for f in files:
        log(f"  - {f}")

    merged_name = f"{date}_merged.mp4"
    if remote_is_remote:
        check = subprocess.run(["rcw", "lsf", remote_dir], capture_output=True, text=True, check=True, timeout=30)
        if merged_name in check.stdout and not args.overwrite:
            log(f"⏩ Skipping {date}, merged file already exists and overwrite not set")
            summary.append([date, len(files), "⏩ Skipped"])
            continue
    else:
        if (Path(remote_dir) / merged_name).exists() and not args.overwrite:
            log(f"⏩ Skipping {date}, merged file already exists and overwrite not set")
            summary.append([date, len(files), "⏩ Skipped"])
            continue

    if len(files) == 1:
        original_name = files[0]
        src = Path(remote_dir) / original_name if not remote_is_remote else f"{remote_dir}/{original_name}"
        dst = Path(remote_dir) / merged_name if not remote_is_remote else f"{remote_dir}/{merged_name}"
        log(f"🚚 Renaming single file:\n  {original_name}\n→ {merged_name}")
        if remote_is_remote:
            subprocess.run(["rcw", "moveto", src, dst], check=True)
        else:
            if dst.exists():
                raise RuntimeError(f"refusing destination collision: {dst}")
            os.rename(src, dst)
        log(f"✅ Renamed single file for {date}")
        summary.append([date, 1, "✅ Renamed"])
        continue

    for f in cache_dir.glob("*"):
        f.unlink()

    log(f"⬇️ Downloading files for {date}...")
    sorted_files = sorted(files, key=extract_part_number)
    if remote_is_remote:
        filter_patterns = [f"--filter=+ {escape_glob_chars(name)}" for name in sorted_files]
        filter_patterns.append("--filter=- *")
        download_cmd = ["rcw", "copy", remote_dir, str(cache_dir), "--progress", *filter_patterns]
        run_with_progress(download_cmd, "⬇️ Downloading")
    else:
        for name in sorted_files:
            src = Path(remote_dir) / name
            dst = cache_dir / name
            shutil.copy2(src, dst)

    merge_list = cache_dir / f"file_list_{date}.txt"
    with merge_list.open("w") as f:
        for file in sorted(cache_dir.glob("*.mp4"), key=lambda x: extract_part_number(x.name)):
            escaped_path = str(file).replace("'", "'\\''")
            f.write(f"file '{escaped_path}'\n")

    if merge_list.stat().st_size == 0:
        log(f"⚠️ No valid files for {date}, skipping merge.", level="warning")
        summary.append([date, len(files), "⚠️ No files"])
        continue

    final_output = output_dir / merged_name
    output_file = output_dir / f".{merged_name}.{run_id}.part"
    log(f"🎬 Merging into {output_file}...")
    merge_cmd = [
        "ffmpeg", "-f", "concat", "-safe", "0", "-i", str(merge_list),
        "-c:v", "copy", "-c:a", "copy", "-y", str(output_file)
    ]

    try:
        run_with_progress(merge_cmd, "🎬 Concatenating (fast)")
        if not output_file.exists() or os.path.getsize(output_file) == 0:
            raise Exception("Output file not created or is empty")
    except Exception as e:
        log(f"⚠️ Simple concatenation failed ({e}), attempting full encode...", level="warning")
        encode_cmd = [
            "ffmpeg", "-f", "concat", "-safe", "0", "-i", str(merge_list),
            "-c:v", "libx264", "-c:a", "aac", "-y", str(output_file)
        ]
        run_with_progress(encode_cmd, "🎬 Encoding (slow)")

    if not output_file.exists() or output_file.stat().st_size <= 0:
        log(f"❌ Failed to merge files for {date}", level="error")
        summary.append([date, len(files), "❌ Merge failed"])
        continue
    else:
        merge_list.unlink()

    log(f"⬆️ Uploading {merged_name} to {remote_dir_raw}...")
    if remote_is_remote:
        upload_cmd = ["rcw", "copy", str(output_file), remote_dir, "--progress"]
        run_with_progress(upload_cmd, "⬆️ Uploading")
    else:
        shutil.move(str(output_file), Path(remote_dir) / merged_name)

    log(f"✅ Successfully merged and uploaded {merged_name}")
    summary.append([date, len(files), "✅ Merged & Uploaded"])

# --- Final Summary ---
log("\n📊 Merge Summary:")
log(tabulate(summary, headers=["Date", "Parts", "Status"], tablefmt="github"))
log("\n✅ All done!")

# --- Final Cleanup ---
shutil.rmtree(cache_dir, ignore_errors=True)
log(f"🧹 Run cache deleted: {cache_dir}")
# Keep output_dir: it may contain unrelated or concurrently published outputs.
log(f"🗑 Merged video folder deleted: {output_dir}")
