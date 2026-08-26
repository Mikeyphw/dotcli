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
    source_name = Path(source).name
    for excl in excludes:
        rel = Path(excl)
        if rel.is_absolute() or ".." in rel.parts:
            raise ValueError(f"exclude must be relative to source: {excl}")
        cmd += ["--exclude", f"{source_name}/{rel.as_posix()}"]
    cmd += ["-C", str(Path(source).parent), str(Path(source).name)]
    return cmd

def move_file(temp_path, target, final_name):
    if ":" in target:
        remote = target.rstrip("/") + "/" + final_name
        subprocess.run(["rclone", "copyto", str(temp_path), remote], check=True)
    else:
        target_path = Path(target).expanduser()
        target_path.mkdir(parents=True, exist_ok=True)
        final_path = target_path / final_name
        if final_path.exists():
            raise FileExistsError(f"destination already exists: {final_path}")
        fd, staged_name = tempfile.mkstemp(prefix=f".{final_name}.", suffix=".partial", dir=target_path)
        os.close(fd); os.unlink(staged_name)
        staged_path = Path(staged_name)
        try:
            shutil.copy2(temp_path, staged_path)
            os.replace(staged_path, final_path)
        finally:
            staged_path.unlink(missing_ok=True)

def main():
    args = parse_args()
    source = Path(args.source).resolve()
    if not source.is_dir():
        notify_termux(f"❌ Source folder not found: {source}")
        console.print(f"[red]Error:[/red] Source folder does not exist: {source}")
        return 1

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    identity = hashlib.sha256(str(source).encode()).hexdigest()[:10]
    base_name = source.name + "_backup_" + identity + "_" + timestamp + "_" + uuid.uuid4().hex[:8]
    suffix = ".tar.zst" if args.compress else ".tar"
    fd, temp_name = tempfile.mkstemp(prefix=f".{base_name}.", suffix=suffix + ".partial", dir=tempfile.gettempdir())
    os.close(fd)
    temp_path = Path(temp_name)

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
            list_cmd = ["tar"] + (["-I", "zstd"] if args.compress else []) + ["-tf", str(temp_path)]
            listed = subprocess.run(list_cmd, check=True, capture_output=True, text=True).stdout.splitlines()
            for excl in args.exclude:
                prefix = f"{source.name}/{Path(excl).as_posix()}".rstrip("/")
                if any(member.rstrip("/") == prefix or member.startswith(prefix + "/") for member in listed):
                    raise RuntimeError(f"excluded path leaked into archive: {excl}")
            progress.update(task, description="Archive created and verified")

            task = progress.add_task("Moving archive...", start=False)
            progress.start_task(task)
            move_file(temp_path, args.target, base_name + suffix)
            progress.update(task, description="Archive moved")

            temp_path.unlink(missing_ok=True)

            if args.delete:
                task = progress.add_task("Deleting original folder...", start=False)
                progress.start_task(task)
                shutil.rmtree(source)
                progress.update(task, description="Original folder deleted")

        notify_termux(f"✅ Backup complete: {base_name + suffix}")
        console.print(f"[bold green]✅ Backup complete:[/bold green] {base_name + suffix}")
        return 0

    except Exception as e:
        error_msg = f"❌ Backup failed: {str(e)}"
        notify_termux(error_msg)
        console.print(f"[bold red]{error_msg}[/bold red]")
        temp_path.unlink(missing_ok=True)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())