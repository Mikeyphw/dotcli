import os
import sys
import subprocess
import time
import threading
from rich.console import Console
from rich.table import Table

console = Console()

def is_file_in_use(file_path):
    """Check if a file is currently in use by trying to open it exclusively."""
    try:
        with open(file_path, 'r+'):
            return False
    except IOError:
        return True

def get_video_resolution(file_path):
    """Get the resolution of the video file using ffprobe."""
    try:
        console.log(f"[yellow]Getting resolution for: {file_path}[/yellow]")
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
                    clean_part = part.split(' ')[0]
                    if len(clean_part.split('x')) == 2:
                        try:
                            width, height = map(int, clean_part.split('x'))
                            return clean_part
                        except ValueError:
                            continue
        return None
    except Exception as e:
        console.log(f"[red]Error in get_video_resolution: {str(e)}[/red]")
        return None

def is_rclone_remote(path):
    """Check if the path is a rclone remote (contains ':')."""
    return ':' in path and not path.startswith(('http://', 'https://'))

def rclone_move_with_progress(source, destination):
    """Move file using rclone with progress display."""
    rclone_path = os.path.expanduser("$HOME/.local/bin/rclone")
    try:
        console.log(f"[cyan]Starting to move {source} to {destination}...[/cyan]")
        process = subprocess.Popen(
            [rclone_path, "move", source, destination, "--progress", "--transfers=12", "--progress-terminal-title"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=1,
            universal_newlines=True
        )
        for line in process.stdout:
            console.log(f"[cyan]{line.strip()}[/cyan]")
        return process.wait() == 0
    except Exception as e:
        console.log(f"[red]Error moving with rclone: {e}[/red]")
        return False

def tail_log_file(log_file, stop_event, current_file_index, total_files):
    """Tail the log file for encoding progress."""
    with open(log_file, 'r') as log:
        log.seek(0, os.SEEK_END)
        while not stop_event.is_set():
            line = log.readline()
            if line:
                if line.startswith("Encoding:"):
                    console.log(f"\r{line.strip()} (File {current_file_index}/{total_files})", end="")
            else:
                time.sleep(0.5)

def monitor_output_size(process, input_size, output_file, stop_event, exceeded_flag):
    """Monitor output file size."""
    while not stop_event.is_set():
        if os.path.isfile(output_file):
            output_size = os.path.getsize(output_file)
            if output_size > input_size:
                console.log(f"[red]Output file size exceeded input size. Terminating encoding process...[/red]")
                process.terminate()
                exceeded_flag[0] = True
                break
        time.sleep(1)

def format_size_mb(size_bytes):
    """Convert bytes to MB with 2 decimals."""
    return size_bytes / (1024 * 1024)

def handle_output_file(source_path, output_file, input_size):
    """Handle the output file movement/deletion based on size comparison."""
    try:
        if os.path.isfile(output_file):
            output_size = os.path.getsize(output_file)
            if output_size < input_size:
                os.remove(source_path)
                console.log(f"[green]Deleted source file: {source_path}[/green]")
                input_size_mb = format_size_mb(input_size)
                output_size_mb = format_size_mb(output_size)
                size_diff_mb = format_size_mb(input_size - output_size)
                reduction_pct = ((input_size - output_size) / input_size) * 100
                return True, input_size_mb, output_size_mb, reduction_pct, size_diff_mb
            else:
                os.remove(output_file)
                console.log(f"[yellow]Output was larger - kept original at destination[/yellow]")
                return True, *format_file_stats(input_size, input_size)
        return False, 0, 0, 0, 0
    except Exception as e:
        console.log(f"[red]Error handling output file: {e}[/red]")
        return False, 0, 0, 0, 0

def format_file_stats(input_size, output_size):
    """Format file size statistics for return."""
    input_size_mb = format_size_mb(input_size)
    output_size_mb = format_size_mb(output_size)
    size_diff_mb = format_size_mb(input_size - output_size)
    reduction_pct = ((input_size - output_size) / input_size) * 100 if input_size else 0
    return input_size_mb, output_size_mb, reduction_pct, size_diff_mb

def main(input_dir, target_dir, preset, sort_order, watch_mode=False):
    if not is_rclone_remote(target_dir):
        os.makedirs(target_dir, exist_ok=True)

    completed_outputs = []
    current_output_file = None

    try:
        while True:
            open(log_file, 'w').close()

            video_extensions = ('.mp4', '.mkv', '.avi', '.mov', '.flv', '.wmv', '.webm', '.m4v')
            video_files = [
                f for f in os.listdir(input_dir)
                if f.lower().endswith(video_extensions) and os.path.isfile(os.path.join(input_dir, f))
            ]

            if not video_files:
                if watch_mode:
                    console.log("[yellow]No video files found, watching for new files...[/yellow]")
                    time.sleep(10)
                    continue
                else:
                    console.log("[yellow]No more video files to process. Exiting...[/yellow]")
                    break

            reverse_order = sort_order.lower() == 'd'
            video_files.sort(key=lambda f: os.path.getsize(os.path.join(input_dir, f)), reverse=reverse_order)
            total_files = len(video_files)

            stop_event = threading.Event()
            log_thread = threading.Thread(target=tail_log_file, args=(log_file, stop_event, 0, total_files))
            log_thread.start()

            try:
                for index, source_file in enumerate(video_files, start=1):
                    source_path = os.path.join(input_dir, source_file)

                    if is_file_in_use(source_path):
                        console.log(f"[yellow]Skipping {source_file} because it is currently in use.[/yellow]")
                        continue

                    output_file = os.path.join(target_dir, f"{os.path.splitext(source_file)[0]}.mp4")

                    # Check if the output file already exists
                    if os.path.isfile(output_file):
                        console.log(f"[yellow]Output file already exists: {output_file}. Skipping encoding.[/yellow]")
                        continue

                    current_output_file = output_file
                    input_size = os.path.getsize(source_path)

                    start_time = time.time()
                    exceeded_flag = [False]

                    try:
                        # Determine preset based on resolution
                        if preset in ["480", "480p", "480p30"]:
                            resolution = get_video_resolution(source_path)
                            if resolution:
                                width, height = map(int, resolution.split('x'))
                                if height <= 480:
                                    preset = "Fast 480p30"
                                else:
                                    preset = "Very Fast 480p30"

                        with open(log_file, 'a') as log:
                            process = subprocess.Popen(
                                ["gamemoderun", "flatpak", "run", "--command=HandBrakeCLI", "fr.handbrake.ghb",
                                 "-i", source_path, "-o", output_file, "--preset", preset],
                                stdout=subprocess.DEVNULL,  # Suppress stdout
                                stderr=subprocess.DEVNULL   # Suppress stderr
                            )

                            os.system(f"sudo renice -n -20 -p {process.pid}")

                            monitor_stop_event = threading.Event()
                            monitor_thread = threading.Thread(
                                target=monitor_output_size,
                                args=(process, input_size, output_file, monitor_stop_event, exceeded_flag)
                            )
                            monitor_thread.start()

                            process.wait()  # Wait for process to complete
                            monitor_stop_event.set()
                            monitor_thread.join()

                        stop_event.set()
                        log_thread.join()
                        stop_event.clear()
                        log_thread = threading.Thread(target=tail_log_file, args=(log_file, stop_event, index, total_files))
                        log_thread.start()

                        if not os.path.isfile(output_file):
                            console.log(f"[red]Output file not created for {source_file}[/red]")
                            continue

                        if exceeded_flag[0]:
                            console.log(f"[yellow]Encoding cancelled for {source_file} (output too large)[/yellow]")
                            if os.path.isfile(output_file):
                                os.remove(output_file)
                            continue

                        if os.path.isfile(output_file):
                            success, input_mb, output_mb, reduction, diff_mb = handle_output_file(
                                source_path, output_file, input_size
                            )
                            if success:
                                completed_outputs.append((source_file, input_mb, output_mb, reduction))
                                console.log(f"[green]Compression Info for {source_file}: {input_mb:.2f} MB → {output_mb:.2f} MB ({reduction:.2f}% smaller)[/green]")

                                # Move to rclone destination if applicable
                                if is_rclone_remote(target_dir):
                                    if rclone_move_with_progress(output_file, target_dir):
                                        console.log(f"[green]Successfully moved {output_file} to {target_dir}[/green]")
                                    else:
                                        console.log(f"[red]Failed to move {output_file} to {target_dir}[/red]")
                                else:
                                    console.log(f"[green]Completed {source_file}[/green]")
                            else:
                                console.log(f"[red]Output file handling failed for {source_file}[/red]")
                        else:
                            console.log(f"[red]Output file not created for {source_file}[/red]")

                    except subprocess.CalledProcessError as e:
                        console.log(f"[red]Encoding failed for {source_file}: {e}[/red]")

            finally:
                stop_event.set()
                log_thread.join()

            console.log("[bold]Encoding Summary:[/bold]")
            table = Table(title="Encoding Summary")
            table.add_column("File", justify="left")
            table.add_column("Original Size (MB)", justify="right")
            table.add_column("New Size (MB)", justify="right")
            table.add_column("Reduction (%)", justify="right")

            for file, orig_size, new_size, reduction in completed_outputs:
                table.add_row(file, f"{orig_size:.2f}", f"{new_size:.2f}", f"{reduction:.2f}")

            console.print(table)

            if not watch_mode:
                break

            time.sleep(10)

    except KeyboardInterrupt:
        console.log("[yellow]Interrupted - cleaning up...[/yellow]")
        if current_output_file and os.path.isfile(current_output_file):
            try:
                os.remove(current_output_file)
            except Exception as e:
                console.log(f"[red]Cleanup failed: {e}[/red]")

if __name__ == "__main__":
    if len(sys.argv) < 5 or len(sys.argv) > 6:
        console.log("[red]Usage: python encoding_script.py <input_directory> <target_directory> <preset> <sort_order> [watch][/red]")
        console.log("[yellow]Sort order: 'a' for ascending, 'd' for descending[/yellow]")
        console.log("[yellow]Watch mode (optional): 'true' or 'false'[/yellow]")
        sys.exit(1)

    input_dir = sys.argv[1]
    target_dir = sys.argv[2]
    preset = sys.argv[3]
    sort_order = sys.argv[4]
    watch_mode = len(sys.argv) == 6 and sys.argv[5].lower() == 'true'

    log_file = os.path.join(input_dir, "encoding_log.txt")
    main(input_dir, target_dir, preset, sort_order, watch_mode)
