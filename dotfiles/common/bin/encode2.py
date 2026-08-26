#!/usr/bin/env python3
# file: encode.py

import os
import sys
import time
import tempfile
import shutil
import subprocess
import argparse
import hashlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from rich.console import Console
from rich.progress import Progress, BarColumn, TimeRemainingColumn, TextColumn, SpinnerColumn, TransferSpeedColumn
from rich.table import Table


def is_termux():
    return 'com.termux' in os.environ.get('PREFIX', '')


def command_exists(cmd):
    return shutil.which(cmd) is not None


def run_in_tmux(console):
    """Run script inside persistent tmux session."""
    if "TMUX" in os.environ:
        return

    identity = os.path.realpath(sys.argv[0]) + "\0" + os.getcwd()
    session_name = "encode-" + hashlib.sha256(identity.encode()).hexdigest()[:12]
    python_cmd = shutil.which("python3") or "python3"
    log_file = os.path.expanduser(f"~/encode_tmux_{session_name}.log")

    console.log(f"[green]Launching tmux session: {session_name}[/green]")
    console.log(f"[blue]Logging output to: {log_file}[/blue]")

    result = subprocess.run(
        ["tmux", "new-session", "-A", "-s", session_name, python_cmd, sys.argv[0], *sys.argv[1:]],
        check=False,
    )
    raise SystemExit(result.returncode)


def get_video_resolution(file_path):
    try:
        result = subprocess.run(
            ["ffprobe", file_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True
        )
        video_lines = [line for line in result.stderr.splitlines() if "Video:" in line]
        for line in video_lines:
            parts = line.split(",")
            for part in parts:
                part = part.strip()
                if "x" in part:
                    clean = part.split(" ")[0]
                    if len(clean.split("x")) == 2:
                        try:
                            _, h = map(int, clean.split("x"))
                            return h
                        except ValueError:
                            continue
        return None
    except Exception:
        return None


def choose_preset(preset, source_path, console):
    if preset in ["480", "480p", "480p30"]:
        h = get_video_resolution(source_path)
        if h is not None:
            if h <= 480:
                preset = "Fast 480p30"
            else:
                preset = "Very Fast 480p30"
            console.log(f"[blue]Auto-selected preset: {preset}[/blue]")
    return preset


def run_handbrake_cli(source_path, output_file, preset, console: Console, verbose=False):
    if is_termux():
        hb_cmd = ["HandBrakeCLI", "-i", source_path, "-o", output_file, "--preset", preset]
    else:
        if command_exists("gamemoderun") and command_exists("flatpak"):
            hb_cmd = [
                "gamemoderun", "flatpak", "run", "--command=HandBrakeCLI",
                "fr.handbrake.ghb", "-i", source_path, "-o", output_file, "--preset", preset
            ]
        else:
            hb_cmd = ["HandBrakeCLI", "-i", source_path, "-o", output_file, "--preset", preset]

    process = subprocess.Popen(
        hb_cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        universal_newlines=True,
        bufsize=1
    )

    with Progress(
        SpinnerColumn(),
        TextColumn("[bold blue]{task.description}"),
        BarColumn(),
        "[progress.percentage]{task.percentage:>3.1f}%",
        TextColumn("• {task.fields[fps]} FPS"),
        TextColumn("• ETA {task.fields[eta]}"),
        TransferSpeedColumn(),
        TimeRemainingColumn(),
        console=console,
        transient=True,
    ) as progress:
        task = progress.add_task(
            f"{os.path.basename(source_path)}",
            total=100,
            fps="0.0",
            eta="--:--:--",
        )

        for line in process.stdout:
            line = line.strip()
            if verbose:
                console.log(f"[cyan]{line}[/cyan]")

            if "Encoding:" in line and "%" in line:
                try:
                    percent_str = line.split("%")[0].split()[-1]
                    percent = float(percent_str)

                    fps_val = "?"
                    if "fps" in line:
                        try:
                            fps_val = line.split("fps")[0].split()[-1]
                        except Exception:
                            pass

                    eta_val = "--:--:--"
                    if "ETA" in line:
                        try:
                            eta_val = line.split("ETA")[-1].strip()
                        except Exception:
                            pass

                    progress.update(
                        task,
                        completed=percent,
                        fps=fps_val,
                        eta=eta_val,
                    )
                except Exception:
                    pass

    process.wait()
    return process


def format_size_mb(size_bytes):
    return size_bytes / (1024 * 1024)


def valid_media(path):
    if not os.path.isfile(path) or os.path.getsize(path) <= 0:
        return False
    if shutil.which("ffprobe"):
        probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", path], capture_output=True, text=True)
        if probe.returncode != 0:
            return False
        try:
            return float(probe.stdout.strip()) > 0
        except ValueError:
            return False
    return True

def handle_output_file(source_path, staged_output, final_output, input_size, console):
    if not valid_media(staged_output):
        return False, 0, 0
    output_size=os.path.getsize(staged_output)
    if output_size >= input_size:
        os.remove(staged_output)
        console.log(f"[yellow]Keeping original; encoded output was not smaller: {os.path.basename(source_path)}[/yellow]")
        return False, format_size_mb(input_size), format_size_mb(output_size)
    os.replace(staged_output, final_output)
    os.remove(source_path)
    return True, format_size_mb(input_size), format_size_mb(output_size)

def encode_one(source_file, input_dir, target_dir, preset, console, verbose):
    source_path=os.path.join(input_dir,source_file)
    final_output=os.path.join(target_dir,f"{os.path.splitext(source_file)[0]}.mp4")
    fd,staged=tempfile.mkstemp(prefix=f".{os.path.basename(final_output)}.",suffix=".partial.mp4",dir=target_dir); os.close(fd); os.unlink(staged)
    input_size=os.path.getsize(source_path); chosen_preset=choose_preset(preset,source_path,console)
    try:
        process=run_handbrake_cli(source_path,staged,chosen_preset,console,verbose=verbose)
        if process.returncode != 0:
            console.log(f"[red]Encoding failed ({process.returncode}): {source_file}[/red]"); return None
        success,in_mb,out_mb=handle_output_file(source_path,staged,final_output,input_size,console)
        if success:
            change=((in_mb-out_mb)/in_mb*100) if in_mb else 0; return (source_file,in_mb,out_mb,change)
        return None
    finally:
        try: os.remove(staged)
        except FileNotFoundError: pass

def process_files(input_dir, target_dir, preset, sort_order, watchdog, verbose, workers):
    console = Console(force_terminal=True, log_path=os.path.expanduser("~/encode_tmux_debug.log"))
    completed = []

    while True:
        video_exts = ('.mp4', '.mkv', '.avi', '.mov', '.flv', '.wmv', '.webm', '.m4v', '.ts')
        video_files = [
            f for f in os.listdir(input_dir)
            if f.lower().endswith(video_exts) and os.path.isfile(os.path.join(input_dir, f))
        ]

        if not video_files:
            if watchdog:
                console.log("[yellow]No files found, watching...[/yellow]")
                time.sleep(10)
                continue
            else:
                break

        reverse = sort_order.lower() == "d"
        video_files.sort(key=lambda f: os.path.getsize(os.path.join(input_dir, f)), reverse=reverse)

        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {executor.submit(encode_one, f, input_dir, target_dir, preset, console, verbose): f for f in video_files}
            for future in as_completed(futures):
                result = future.result()
                if result:
                    completed.append(result)
                    file, in_mb, out_mb, change = result
                    if change >= 0:
                        console.log(f"[green]Completed {file}[/green] "
                                    f"[blue]({in_mb:.2f}MB → {out_mb:.2f}MB, {change:.2f}% smaller)[/blue]")
                    else:
                        console.log(f"[green]Completed {file}[/green] "
                                    f"[red]({in_mb:.2f}MB → {out_mb:.2f}MB, {abs(change):.2f}% larger)[/red]")

        if not watchdog:
            break
        time.sleep(10)

    if completed:
        table = Table(title="Encoding Summary")
        table.add_column("File")
        table.add_column("Original (MB)", justify="right")
        table.add_column("Output (MB)", justify="right")
        table.add_column("Change", justify="right")

        total_in, total_out = 0, 0
        for file, orig, new, change in completed:
            total_in += orig
            total_out += new
            if change >= 0:
                table.add_row(file, f"{orig:.2f}", f"{new:.2f}", f"{change:.2f}% smaller")
            else:
                table.add_row(file, f"{orig:.2f}", f"{new:.2f}", f"{abs(change):.2f}% larger")

        total_change = ((total_in - total_out) / total_in * 100) if total_in else 0
        table.add_row("TOTAL", f"{total_in:.2f}", f"{total_out:.2f}",
                      f"{total_change:.2f}% smaller" if total_change >= 0 else f"{abs(total_change):.2f}% larger")
        console.print(table)


def main():
    parser = argparse.ArgumentParser(description="Batch encode videos with HandBrakeCLI")
    parser.add_argument("input_dir", help="Directory with source videos")
    parser.add_argument("target_dir", help="Directory to save encoded videos")
    parser.add_argument("preset", help="HandBrake preset name (e.g. 480p30, Fast 1080p30)")
    parser.add_argument("sort_order", choices=["a", "d"], help="Sort by size ascending (a) or descending (d)")
    parser.add_argument("--watchdog", action="store_true", help="Keep scanning for new files")
    parser.add_argument("--verbose", action="store_true", help="Show full HandBrakeCLI output")
    parser.add_argument("--workers", type=int, default=2, help="Number of parallel encodes")
    args = parser.parse_args()

    console = Console(force_terminal=True, log_path=os.path.expanduser("~/encode_tmux_debug.log"))
    run_in_tmux(console)

    os.makedirs(args.target_dir, exist_ok=True)
    process_files(args.input_dir, args.target_dir, args.preset, args.sort_order, args.watchdog, args.verbose, args.workers)


if __name__ == "__main__":
    main()
