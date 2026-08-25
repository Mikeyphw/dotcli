#!/usr/bin/env python3

import argparse
import os
import shutil
import subprocess
import tempfile
import uuid
import hashlib
from datetime import datetime
from pathlib import Path
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn
from tqdm import tqdm

console = Console()

def notify_termux(message: str):
    try:
        subprocess.run(["termux-toast", message], check=True)
        subprocess.run(["termux-vibrate"], check=True)
    except Exception as e:
        console.print(f"[red]Failed to send Termux notification:[/red] {e}")

def parse_args():
    parser = argparse.ArgumentParser(description="Backup and move a folder with optional compression and deletion.")
    parser.add_argument("source", help="Folder to compress and move")
    parser.add_argument("target", help="Target directory or rclone remote")
    parser.add_argument("--exclude", nargs="*", default=[], help="Subfolders to exclude from backup")
    parser.add_argument("--delete", action="store_true", help="Delete original folder after moving")
    parser.add_argument("--compress", action="store_true", help="Compress the folder before moving")
    return parser.parse_args()

def build_tar_command(source, temp_path, excludes, compress):
    cmd = ["tar"]
    if compress:
        cmd += ["-I", "zstd"]
    cmd += ["-cf", str(temp_path)]
    for excl in excludes:
        cmd += ["--exclude", str(Path(source) / excl)]
    cmd += ["-C", str(Path(source).parent), str(Path(source).name)]
    return cmd

def move_file(temp_path, target):
    if ":" in target:
        # Remote target via rclone
        cmd = ["rclone", "copy", str(temp_path), target]
        subprocess.run(cmd, check=True)
    else:
        # Local target
        target_path = Path(target)
        target_path.mkdir(parents=True, exist_ok=True)
        shutil.move(str(temp_path), str(target_path / temp_path.name))

def main():
    args = parse_args()
    source = Path(args.source).resolve()
    if not source.is_dir():
        notify_termux(f"❌ Source folder not found: {source}")
        console.print(f"[red]Error:[/red] Source folder does not exist: {source}")
        return

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base_name = source.name + "_backup_" + timestamp
    suffix = ".tar.zst" if args.compress else ".tar"
    temp_path = Path(tempfile.gettempdir()) / (base_name + suffix)

    console.print(f"[bold cyan]📁 Source:[/bold cyan] {source}")
    console.print(f"[bold yellow]🚫 Exclude:[/bold yellow] {args.exclude if args.exclude else 'None'}")
    console.print(f"[bold green]🗜️ Compress:[/bold green] {'Yes' if args.compress else 'No'}")
    console.print(f"[bold magenta]📦 Target:[/bold magenta] {args.target}")
    console.print(f"[bold blue]📂 Temp file:[/bold blue] {temp_path}")

    try:
        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
            task = progress.add_task("Creating archive...", start=False)
            cmd = build_tar_command(source, temp_path, args.exclude, args.compress)
            progress.start_task(task)
            subprocess.run(cmd, check=True)
            progress.update(task, description="Archive created")

            task = progress.add_task("Moving archive...", start=False)
            progress.start_task(task)
            move_file(temp_path, args.target)
            progress.update(task, description="Archive moved")

            temp_path.unlink(missing_ok=True)

            if args.delete:
                task = progress.add_task("Deleting original folder...", start=False)
                progress.start_task(task)
                shutil.rmtree(source)
                progress.update(task, description="Original folder deleted")

        notify_termux(f"✅ Backup complete: {base_name + suffix}")
        console.print(f"[bold green]✅ Backup complete:[/bold green] {base_name + suffix}")

    except Exception as e:
        error_msg = f"❌ Backup failed: {str(e)}"
        notify_termux(error_msg)
        console.print(f"[bold red]{error_msg}[/bold red]")

if __name__ == "__main__":
    main()