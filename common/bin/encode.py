#!/usr/bin/env python3
import os
import sys
import subprocess
import time
import shutil
import datetime
from rich.console import Console
import threading

def is_termux():
    return 'com.termux' in os.environ.get('PREFIX', '')

def command_exists(cmd):
    return shutil.which(cmd) is not None

def get_rclone_path():
    rclone_path = shutil.which("rclone")
    if rclone_path:
        return rclone_path
    return os.path.expanduser("~/.local/bin/rclone")

def run_in_tmux(console):
    """Run entire script in a persistent tmux session with live output."""
    if "TMUX" in os.environ:
        return  # already inside tmux

    session_name = "encode_encode"
    python_cmd = shutil.which("python3") or "python3"
    script_cmd = " ".join([python_cmd] + sys.argv)
    log_file = os.path.expanduser("~/encode_tmux_debug.log")

    console.log(f"[green]Launching tmux session: {session_name}[/green]")
    console.log(f"[blue]Logging output to: {log_file}[/blue]")

    # Run tmux attached with tee for live output + logging
    tmux_cmd = (
        f"tmux new-session -A -s {session_name} "
        f"'{script_cmd} 2>&1 | tee {log_file}; read -p \"Press Enter to exit tmux session...\"'"
    )

    subprocess.run(tmux_cmd, shell=True)
    sys.exit(0)  # Exit original process; tmux handles script

def tail_log_file(log_file, stop_event):
    """Optional: tail the log file in real-time inside script."""
    try:
        with open(log_file, "r") as f:
            f.seek(0, 2)  # Go to end
            while not stop_event.is_set():
                line = f.readline()
                if line:
                    print(line, end="")
                else:
                    time.sleep(0.5)
    except Exception as e:
        console = Console()
        console.log(f"[red]Error tailing log file: {e}[/red]")

def is_file_in_use(file_path):
    try:
        with open(file_path, 'r+'):
            return False
    except IOError:
        return True

def get_video_resolution(file_path):
    """Get resolution via ffprobe."""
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
                            w, h = map(int, clean.split("x"))
                            return clean
                        except ValueError:
                            continue
        return None
    except Exception:
        return None

def is_rclone_remote(path):
    return ':' in path and not path.startswith(('http://', 'https://'))

def rclone_move_with_progress(source, destination, console):
    rclone_path = get_rclone_path()
    try:
        process = subprocess.Popen(
            [rclone_path, "move", source, destination, "--progress", "--transfers=12", "--progress-terminal-title"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            universal_newlines=True
        )
        for line in process.stdout:
            console.log(f"[cyan]{line.strip()}[/cyan]")
        return process.wait() == 0
    except Exception as e:
        console.log(f"[red]Error moving with rclone: {e}[/red]")
        return False

def format_size_mb(size_bytes):
    return size_bytes / (1024 * 1024)

def handle_output_file(source_path, output_file, input_size, console, target_dir):
    try:
        if os.path.isfile(output_file):
            output_size = os.path.getsize(output_file)

            if output_size < input_size:
                os.remove(source_path)
                input_mb = format_size_mb(input_size)
                output_mb = format_size_mb(output_size)
                diff_mb = input_mb - output_mb
                reduction = (diff_mb / input_mb) * 100
                console.log(f"[green]{os.path.basename(source_path)}: {input_mb:.2f} MB → {output_mb:.2f} MB ({reduction:.2f}% smaller)[/green]")
                return True, input_mb, output_mb, reduction

            else:
                ext = os.path.splitext(source_path)[1].lower()
                if ext == ".mp4":
                    dest_file = os.path.join(target_dir, os.path.basename(source_path))
                    shutil.copy2(source_path, dest_file)
                    if os.path.isfile(output_file):
                        os.remove(output_file)
                    os.remove(source_path)
                    input_mb = format_size_mb(input_size)
                    console.log(f"[yellow]{os.path.basename(source_path)}: {input_mb:.2f} MB (kept original MP4)[/yellow]")
                    return True, input_mb, input_mb, 0
                else:
                    os.remove(source_path)
                    input_mb = format_size_mb(input_size)
                    output_mb = format_size_mb(output_size)
                    increase = ((output_size - input_size) / input_size) * 100
                    console.log(f"[yellow]{os.path.basename(source_path)}: {input_mb:.2f} MB → {output_mb:.2f} MB ({increase:.2f}% larger)[/yellow]")
                    return True, input_mb, output_mb, -increase

        console.log(f"[red]Output not found: {output_file}[/red]")
        return False, 0, 0, 0
    except Exception as e:
        console.log(f"[red]Error handling output: {e}[/red]")
        return False, 0, 0, 0



def run_handbrake_cli(source_path, output_file, preset, console: Console, verbose=False):
    """Run HandBrakeCLI and display live progress with rich, optionally verbose logging."""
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

    try:
        if command_exists("renice"):
            subprocess.run(["sudo", "renice", "-n", "-20", "-p", str(process.pid)], check=False)
    except Exception as e:
        console.log(f"[yellow]Could not renice: {e}[/yellow]")

    try:
        for line in process.stdout:
            line = line.strip()
            if verbose:
                # Log all output lines
                console.log(f"[cyan]{line}[/cyan]")
            else:
                # Only show progress-related lines
                if any(keyword in line for keyword in ["Encoding:", "FPS:", "Progress:"]):
                    console.print(f"[cyan]{line}[/cyan]", end="\r")
    except Exception as e:
        console.log(f"[red]Error reading HandBrake output: {e}[/red]")

    process.wait()
    console.print("")  # move to a new line after encoding finishes
    return process

import sys  # ensure this is at the top of your script

def main(input_dir, target_dir, preset, sort_order, watch_mode=False, verbose=False):
    console = Console()
    if not is_rclone_remote(target_dir):
        os.makedirs(target_dir, exist_ok=True)

    completed = []
    current_output_file = None  # Track current output file

    try:
        while True:
            video_exts = ('.mp4', '.mkv', '.avi', '.mov', '.flv', '.wmv', '.webm', '.m4v', '.ts')
            video_files = [
                f for f in os.listdir(input_dir)
                if f.lower().endswith(video_exts) and os.path.isfile(os.path.join(input_dir, f))
            ]

            if not video_files:
                if watch_mode:
                    console.log("[yellow]No files found, watching...[/yellow]")
                    time.sleep(10)
                    continue
                else:
                    console.log("[yellow]No more files. Exiting.[/yellow]")
                    break

            reverse = sort_order.lower() == "d"
            video_files.sort(key=lambda f: os.path.getsize(os.path.join(input_dir, f)), reverse=reverse)

            for source_file in video_files:
                source_path = os.path.join(input_dir, source_file)

                if is_file_in_use(source_path):
                    console.log(f"[yellow]Skipping {source_file}, file in use.[/yellow]")
                    continue

                output_file = os.path.join(target_dir, f"{os.path.splitext(source_file)[0]}.mp4")
                current_output_file = output_file  # Set current output file here

                if os.path.isfile(output_file):
                    console.log(f"[yellow]Output exists: {output_file}, skipping.[/yellow]")
                    current_output_file = None
                    continue

                input_size = os.path.getsize(source_path)

                # Improved preset selection with logging
                if preset in ["480", "480p", "480p30"]:
                    resolution = get_video_resolution(source_path)
                    if resolution:
                        try:
                            _, h_str = resolution.split("x")
                            h = int(h_str)
                            if h <= 480:
                                chosen_preset = "Fast 480p30"
                            else:
                                chosen_preset = "Very Fast 480p30"
                            console.log(f"[blue]Selected preset '{chosen_preset}' based on video height {h}[/blue]")
                            preset = chosen_preset
                        except Exception as e:
                            console.log(f"[yellow]Warning: Could not parse resolution '{resolution}': {e}[/yellow]")

                process = run_handbrake_cli(source_path, output_file, preset, console, verbose=verbose)
                process.wait()

                current_output_file = None  # Reset after encoding finishes

                if not os.path.isfile(output_file):
                    console.log(f"[red]Encoding failed: {source_file}[/red]")
                    continue

                success, in_mb, out_mb, change = handle_output_file(source_path, output_file, input_size, console, target_dir)
                if success:
                    completed.append((source_file, in_mb, out_mb, change))
                    if is_rclone_remote(target_dir):
                        if rclone_move_with_progress(output_file, target_dir, console):
                            console.log(f"[green]Moved {output_file} → {target_dir}[/green]")
                        else:
                            console.log(f"[red]Failed to move {output_file}[/red]")
                    else:
                        console.log(f"[green]Completed {source_file}[/green]")

            console.log("[bold]Encoding Summary:[/bold]")
            for file, orig, new, change in completed:
                if change >= 0:
                    console.log(f"{file}: {orig:.2f} MB → {new:.2f} MB ({change:.2f}% smaller)")
                else:
                    console.log(f"{file}: {orig:.2f} MB → {new:.2f} MB ({abs(change):.2f}% larger)")

            if not watch_mode:
                break
            time.sleep(10)

    except KeyboardInterrupt:
        console.log("[yellow]Interrupted. Cleaning up...[/yellow]")
        if current_output_file and os.path.isfile(current_output_file):
            try:
                os.remove(current_output_file)
                console.log(f"[yellow]Deleted unfinished output file: {current_output_file}[/yellow]")
            except Exception as e:
                console.log(f"[red]Failed to delete unfinished output file: {e}[/red]")
        sys.exit(0)

if __name__ == "__main__":
    console = Console()
    run_in_tmux(console)  # start in persistent tmux session

    if len(sys.argv) < 5 or len(sys.argv) > 7:
        print("Usage: python encode.py <input_dir> <target_dir> <preset> <sort_order> [watch] [verbose]")
        sys.exit(1)

    input_dir = sys.argv[1]
    target_dir = sys.argv[2]
    preset = sys.argv[3]
    sort_order = sys.argv[4]
    watch_mode = len(sys.argv) >= 6 and sys.argv[5].lower() == "true"
    verbose = len(sys.argv) == 7 and sys.argv[6].lower() == "true"

    main(input_dir, target_dir, preset, sort_order, watch_mode, verbose)
