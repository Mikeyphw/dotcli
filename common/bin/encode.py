#!/usr/bin/env python3
import os
import sys
import subprocess
import time
import shutil
from rich.console import Console
from rich.progress import Progress, BarColumn, TimeRemainingColumn, TextColumn, SpinnerColumn, TransferSpeedColumn
from rich.table import Table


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
    """Run entire script in persistent tmux session with live Rich output."""
    if "TMUX" in os.environ:
        return

    session_name = "encode"
    python_cmd = shutil.which("python3") or "python3"
    log_file = os.path.expanduser("~/encode_tmux_debug.log")

    console.log(f"[green]Launching tmux session: {session_name}[/green]")
    console.log(f"[blue]Logging output to: {log_file}[/blue]")

    tmux_cmd = (
        f"tmux new-session -A -s {session_name} "
        f"{python_cmd} {sys.argv[0]} {' '.join(sys.argv[1:])}"
    )
    subprocess.run(tmux_cmd, shell=True)
    sys.exit(0)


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
                            w, h = map(int, clean.split("x"))
                            return clean
                        except ValueError:
                            continue
        return None
    except Exception:
        return None


def run_handbrake_cli(source_path, output_file, preset, console: Console, verbose=False):
    """Run HandBrakeCLI and display live Rich progress bar with FPS & ETA."""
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
            f"Encoding {os.path.basename(source_path)}",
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
                    return True, input_mb, input_mb, 0
                else:
                    os.remove(source_path)
                    input_mb = format_size_mb(input_size)
                    output_mb = format_size_mb(output_size)
                    increase = ((output_size - input_size) / input_size) * 100
                    return True, input_mb, output_mb, -increase
        return False, 0, 0, 0
    except Exception:
        return False, 0, 0, 0


def main(input_dir, target_dir, preset, sort_order, watch_mode=False, verbose=False):
    console = Console(force_terminal=True, log_path=os.path.expanduser("~/encode_tmux_debug.log"))
    if not (":" in target_dir and not target_dir.startswith(("http://", "https://"))):
        os.makedirs(target_dir, exist_ok=True)

    completed = []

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
                output_file = os.path.join(target_dir, f"{os.path.splitext(source_file)[0]}.mp4")

                input_size = os.path.getsize(source_path)

                if preset in ["480", "480p", "480p30"]:
                    resolution = get_video_resolution(source_path)
                    if resolution:
                        try:
                            _, h_str = resolution.split("x")
                            h = int(h_str)
                            preset = "Fast 480p30" if h <= 480 else "Very Fast 480p30"
                            console.log(f"[blue]Preset: {preset}[/blue]")
                        except Exception:
                            pass

                process = run_handbrake_cli(source_path, output_file, preset, console, verbose=verbose)
                process.wait()

                if not os.path.isfile(output_file):
                    console.log(f"[red]Encoding failed: {source_file}[/red]")
                    continue

                success, in_mb, out_mb, change = handle_output_file(source_path, output_file, input_size, console, target_dir)
                if success:
                    completed.append((source_file, in_mb, out_mb, change))
                    if change >= 0:
                        console.log(f"[green]Completed {source_file}[/green] "
                                    f"[blue]({in_mb:.2f}MB → {out_mb:.2f}MB, {change:.2f}% smaller)[/blue]")
                    else:
                        console.log(f"[green]Completed {source_file}[/green] "
                                    f"[red]({in_mb:.2f}MB → {out_mb:.2f}MB, {abs(change):.2f}% larger)[/red]")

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

            if not watch_mode:
                break
            time.sleep(10)

    except KeyboardInterrupt:
        console.log("[yellow]Interrupted. Cleaning up...[/yellow]")
        if completed:
            console.log("[yellow]Showing summary of already completed encodes...[/yellow]")
            table = Table(title="Encoding Summary (Partial)")
            table.add_column("File")
            table.add_column("Original (MB)", justify="right")
            table.add_column("Output (MB)", justify="right")
            table.add_column("Change", justify="right")
            for file, orig, new, change in completed:
                if change >= 0:
                    table.add_row(file, f"{orig:.2f}", f"{new:.2f}", f"{change:.2f}% smaller")
                else:
                    table.add_row(file, f"{orig:.2f}", f"{new:.2f}", f"{abs(change):.2f}% larger")
            console.print(table)
        sys.exit(0)

    if not watch_mode:
        input("All videos processed. Press Enter to exit...")


if __name__ == "__main__":
    console = Console(force_terminal=True, log_path=os.path.expanduser("~/encode_tmux_debug.log"))
    run_in_tmux(console)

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
