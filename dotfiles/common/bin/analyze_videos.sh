#!/usr/bin/env python3
# filepath: concat_videos.py

import tempfile
import argparse
import subprocess
import os
import sys
import shutil

def run_cmd(cmd: list[str], dry_run: bool = False) -> int:
    """Run shell command safely with optional dry-run."""
    print(f"{'[DRY RUN]' if dry_run else ''} Running:", " ".join(cmd))
    if dry_run:
        return 0
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return result.returncode

def ffprobe_duration(file_path: str) -> float:
    """Get video duration using ffprobe."""
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", file_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=True
        )
        return float(result.stdout.strip())
    except Exception as e:
        print(f"Error probing duration for {file_path}: {e}")
        return 0.0

def concat_videos(input_file: str, output_file: str, output_dir: str, dry_run: bool):
    """Extract segments and concatenate, with re-encode fallback."""
    base = os.path.basename(input_file)
    duration = ffprobe_duration(input_file)
    if duration <= 0:
        print(f"⚠️  Skipping invalid duration: {base}")
        return False

    mid_start = max(duration / 2 - 15, 0)
    work_dir = tempfile.mkdtemp(prefix="analyze-videos-", dir=output_dir)
    try:
        part1 = os.path.join(work_dir, "part1.mp4")
        part2 = os.path.join(work_dir, "part2.mp4")
        files_txt = os.path.join(work_dir, "files.txt")
        if run_cmd(["ffmpeg", "-y", "-i", input_file, "-t", "60", "-ss", "0", "-c", "copy", part1], dry_run):
            return False
        if run_cmd(["ffmpeg", "-y", "-i", input_file, "-t", "30", "-ss", str(mid_start), "-c", "copy", part2], dry_run):
            return False
        if dry_run:
            print(f"[DRY RUN] Would concat {part1} + {part2} → {output_file}")
            return True

        with open(files_txt, "w", encoding="utf-8") as handle:
            handle.write(f"file '{part1}'\\nfile '{part2}'\\n")
        fd, staged_output = tempfile.mkstemp(prefix=f".{os.path.basename(output_file)}.", suffix=".part.mp4", dir=output_dir)
        os.close(fd); os.unlink(staged_output)
        fast_concat = run_cmd(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", files_txt, "-c", "copy", staged_output]
        )
        if fast_concat != 0:
            print(f"Fast concat failed for {base}, re-encoding...")
            if run_cmd(
                ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", files_txt, "-c:v", "libx264", "-c:a", "aac", staged_output]
            ):
                return False
        if not os.path.isfile(staged_output) or os.path.getsize(staged_output) <= 0 or ffprobe_duration(staged_output) <= 0:
            return False
        os.replace(staged_output, output_file)
        print(f"✅ Done: {output_file}")
        return True
    finally:
        try:
            if 'staged_output' in locals() and os.path.exists(staged_output):
                os.remove(staged_output)
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

def delete_orphaned(output_dir: str, input_dir: str, dry_run: bool):
    """Delete output files with no matching input."""
    print("🧹 Running in DELETE mode...")
    for file in os.listdir(output_dir):
        if not file.lower().endswith("_concat.mp4"):
            continue
        original = file[: -len("_concat.mp4")] + ".mp4"
        original_path = os.path.join(input_dir, original)
        full_path = os.path.join(output_dir, file)
        if not os.path.exists(original_path):
            if dry_run:
                print(f"[DRY RUN] Would delete: {full_path}")
            else:
                print(f"Deleting: {full_path}")
                os.remove(full_path)

def main():
    parser = argparse.ArgumentParser(description="Concatenate trimmed video segments.")
    parser.add_argument("-i", "--input", required=True, help="Input directory containing .mp4 files")
    parser.add_argument("-o", "--output", required=True, help="Output directory for concatenated files")
    parser.add_argument("--delete", action="store_true", help="Delete orphaned output files")
    parser.add_argument("--dry-run", action="store_true", help="Simulate without changes")
    args = parser.parse_args()

    input_dir = args.input
    output_dir = args.output
    dry_run = args.dry_run

    if not os.path.isdir(input_dir):
        print(f"Input directory does not exist: {input_dir}")
        sys.exit(1)

    os.makedirs(output_dir, exist_ok=True)

    if args.delete:
        delete_orphaned(output_dir, input_dir, dry_run)
        return

    for file in sorted(os.listdir(input_dir), key=str.casefold):
        if not file.lower().endswith(".mp4"):
            continue
        if file.lower().endswith("_concat.mp4"):
            # Output files are never eligible as new inputs, including when
            # input and output directories are the same.
            continue
        input_path = os.path.join(input_dir, file)
        output_path = os.path.join(output_dir, f"{os.path.splitext(file)[0]}_concat.mp4")
        if os.path.exists(output_path):
            print(f"Skipping existing file: {output_path}")
            continue
        concat_videos(input_path, output_path, output_dir, dry_run)

if __name__ == "__main__":
    main()
