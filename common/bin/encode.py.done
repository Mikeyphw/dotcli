import os
import sys
import subprocess
import time
import threading
import shutil
import datetime
from rich.console import Console

def is_termux():
    # Termux sets PREFIX env var containing 'com.termux'
    return 'com.termux' in os.environ.get('PREFIX', '')

def command_exists(cmd):
    return shutil.which(cmd) is not None

def get_rclone_path():
    rclone_path = shutil.which("rclone")
    if rclone_path:
        return rclone_path
    return os.path.expanduser("~/.local/bin/rclone")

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
        console = Console()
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

def rclone_move_with_progress(source, destination, console):
    """Move file using rclone with progress display."""
    rclone_path = get_rclone_path()
    try:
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
                    print(f"\r{line.strip()} (File {current_file_index}/{total_files})", end="")
            else:
                time.sleep(0.5)

def monitor_output_size(process, input_size, output_file, stop_event, exceeded_flag):
    """Monitor output file size and set flag if output exceeds input size."""
    while not stop_event.is_set():
        if os.path.isfile(output_file):
            output_size = os.path.getsize(output_file)
            if output_size > input_size:
                exceeded_flag[0] = True
                break
        time.sleep(1)

def format_size_mb(size_bytes):
    """Convert bytes to MB with 2 decimals."""
    return size_bytes / (1024 * 1024)

def handle_output_file(source_path, output_file, input_size, console, target_dir):
    """Handle the output file movement/deletion based on size comparison."""
    try:
        if os.path.isfile(output_file):
            output_size = os.path.getsize(output_file)
            console.log(f"[blue]Output file size: {output_size} bytes, Input file size: {input_size} bytes[/blue]")

            if output_size < input_size:
                # Output is smaller - delete source and keep output
                os.remove(source_path)
                console.log(f"[green]Deleted source file: {source_path}[/green]")
                input_size_mb = format_size_mb(input_size)
                output_size_mb = format_size_mb(output_size)
                size_diff_mb = format_size_mb(input_size - output_size)
                reduction_pct = ((input_size - output_size) / input_size) * 100

                # Log compression details
                console.log(f"[green]{os.path.basename(source_path)}: {input_size_mb:.2f} MB → {output_size_mb:.2f} MB ({reduction_pct:.2f}% smaller)[/green]")
                return True, input_size_mb, output_size_mb, reduction_pct, size_diff_mb

            else:
                # Output is larger - handle based on source file type
                source_ext = os.path.splitext(source_path)[1].lower()

                if source_ext == '.mp4':
                    # Source is already MP4 - copy original to destination
                    destination_file = os.path.join(target_dir, os.path.basename(source_path))
                    shutil.copy2(source_path, destination_file)
                    console.log(f"[yellow]Output was larger and source is MP4 - copied original to: {destination_file}[/yellow]")

                    # Remove the encoded output file since we're using the original
                    if os.path.isfile(output_file):
                        os.remove(output_file)
                        console.log(f"[yellow]Removed encoded output file: {output_file}[/yellow]")

                    # Delete the source file since we've copied it
                    os.remove(source_path)
                    console.log(f"[green]Deleted source file: {source_path}[/green]")

                    # Log no compression details
                    input_size_mb = format_size_mb(input_size)
                    console.log(f"[yellow]{os.path.basename(source_path)}: {input_size_mb:.2f} MB → {input_size_mb:.2f} MB (kept original MP4)[/yellow]")
                    return True, input_size_mb, input_size_mb, 0, 0
                else:
                    # Source is not MP4 - keep the encoded output even though it's larger
                    console.log(f"[yellow]Output was larger but source is not MP4 - keeping encoded file: {output_file}[/yellow]")

                    # Delete the source file since we're keeping the encoded version
                    os.remove(source_path)
                    console.log(f"[green]Deleted source file: {source_path}[/green]")

                    # Log the size increase
                    input_size_mb = format_size_mb(input_size)
                    output_size_mb = format_size_mb(output_size)
                    size_increase_mb = format_size_mb(output_size - input_size)
                    increase_pct = ((output_size - input_size) / input_size) * 100

                    console.log(f"[yellow]{os.path.basename(source_path)}: {input_size_mb:.2f} MB → {output_size_mb:.2f} MB ({increase_pct:.2f}% larger)[/yellow]")
                    return True, input_size_mb, output_size_mb, -increase_pct, -size_increase_mb

        console.log(f"[red]Output file not found: {output_file}[/red]")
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

def run_handbrake_cli(source_path, output_file, preset, log_file, console):
    # Compose the HandBrakeCLI command string
    if is_termux():
        hb_cmd = f"HandBrakeCLI -i '{source_path}' -o '{output_file}' --preset '{preset}'"
    else:
        if command_exists("gamemoderun") and command_exists("flatpak"):
            hb_cmd = f"gamemoderun flatpak run --command=HandBrakeCLI fr.handbrake.ghb -i '{source_path}' -o '{output_file}' --preset '{preset}'"
        else:
            hb_cmd = f"HandBrakeCLI -i '{source_path}' -o '{output_file}' --preset '{preset}'"

    if not command_exists("tmux"):
        console.log("[yellow]tmux not found, running encoding directly[/yellow]")
        with open(log_file, 'a') as log:
            process = subprocess.Popen(
                hb_cmd,
                shell=True,
                stdout=log,
                stderr=subprocess.DEVNULL
            )
        try:
            if command_exists("renice"):
                subprocess.run(["sudo", "renice", "-n", "-20", "-p", str(process.pid)], check=False)
        except Exception as e:
            console.log(f"[yellow]Could not renice process: {e}[/yellow]")
        return process

    # Create a unique tmux session name
    base_name = os.path.splitext(os.path.basename(source_path))[0]
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    session_name = f"encode_{base_name}_{timestamp}"

    # Compose tmux command to run HandBrakeCLI and redirect output to log_file
    tmux_cmd = (
        f"tmux new-session -d -s {session_name} "
        f"\"{hb_cmd} > '{log_file}' 2>&1; "
        f"echo 'Encoding finished for {source_path}'; "
        f"read -p 'Press Enter to close...'\""
    )

    ret = subprocess.run(tmux_cmd, shell=True)
    if ret.returncode != 0:
        console.log(f"[red]Failed to start tmux session for {source_path}[/red]")
        return None

    console.log(f"[green]Started encoding in tmux session: {session_name}[/green]")
    console.log(f"Attach with: tmux attach-session -t {session_name}")

    return session_name

def main(input_dir, target_dir, preset, log_file, sort_order, watch_mode=False):
    console = Console()

    if not is_rclone_remote(target_dir):
        os.makedirs(target_dir, exist_ok=True)

    completed_outputs = []
    current_output_file = None

    try:
        while True:
            open(log_file, 'w').close()

            video_extensions = ('.mp4', '.mkv', '.avi', '.mov', '.flv', '.wmv', '.webm', '.m4v','.ts')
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

                    if os.path.isfile(output_file):
                        console.log(f"[yellow]Output file already exists: {output_file}. Skipping encoding.[/yellow]")
                        continue

                    current_output_file = output_file
                    input_size = os.path.getsize(source_path)

                    # Determine preset based on resolution if preset is 480 variants
                    if preset in ["480", "480p", "480p30"]:
                        resolution = get_video_resolution(source_path)
                        if resolution:
                            width, height = map(int, resolution.split('x'))
                            if height <= 480:
                                preset = "Fast 480p30"
                            else:
                                preset = "Very Fast 480p30"

                    start_time = time.time()
                    exceeded_flag = [False]

                    try:
                        process_or_session = run_handbrake_cli(source_path, output_file, preset, log_file, console)

                        if isinstance(process_or_session, subprocess.Popen):
                            process = process_or_session
                            # renice already done inside run_handbrake_cli
                            monitor_stop_event = threading.Event()
                            monitor_thread = threading.Thread(
                                target=monitor_output_size,
                                args=(process, input_size, output_file, monitor_stop_event, exceeded_flag)
                            )
                            monitor_thread.start()

                            process.wait()
                            monitor_stop_event.set()
                            monitor_thread.join()

                        elif isinstance(process_or_session, str):
                            # tmux session started, wait for it to finish
                            session_name = process_or_session
                            while True:
                                ret = subprocess.run(f"tmux has-session -t {session_name}", shell=True)
                                if ret.returncode != 0:
                                    # Session ended
                                    break
                                time.sleep(5)
                        else:
                            console.log(f"[red]Failed to start encoding for {source_file}[/red]")
                            continue

                        stop_event.set()
                        log_thread.join()
                        stop_event.clear()
                        log_thread = threading.Thread(target=tail_log_file, args=(log_file, stop_event, index, total_files))
                        log_thread.start()

                        if not os.path.isfile(output_file):
                            console.log(f"[red]Output file not created for {source_file}[/red]")
                            continue

                        if isinstance(process_or_session, subprocess.Popen):
                            retcode = process.returncode
                        else:
                            # tmux session finished, assume success (cannot get return code)
                            retcode = 0

                        if retcode != 0 and not exceeded_flag[0]:
                            console.log(f"[red]Encoding failed for {source_file} with return code {retcode}[/red]")
                            if os.path.isfile(output_file):
                                os.remove(output_file)
                            continue

                        success, input_mb, output_mb, reduction, diff_mb = handle_output_file(
                            source_path, output_file, input_size, console, target_dir
                        )
                        if success:
                            completed_outputs.append((source_file, input_mb, output_mb, reduction))

                            if is_rclone_remote(target_dir):
                                if rclone_move_with_progress(output_file, target_dir, console):
                                    console.log(f"[green]Successfully moved {output_file} to {target_dir}[/green]")
                                else:
                                    console.log(f"[red]Failed to move {output_file} to {target_dir}[/red]")
                            else:
                                console.log(f"[green]Completed {source_file}[/green]")
                        else:
                            console.log(f"[red]Output file handling failed for {source_file}[/red]")

                    except subprocess.CalledProcessError as e:
                        console.log(f"[red]Encoding failed for {source_file}: {e}[/red]")

            finally:
                stop_event.set()
                log_thread.join()

            console.log("[bold]Encoding Summary:[/bold]")
            for file, orig_size, new_size, reduction in completed_outputs:
                if reduction >= 0:
                    console.log(f"{file}: {orig_size:.2f} MB → {new_size:.2f} MB ({reduction:.2f}% smaller)")
                else:
                    console.log(f"{file}: {orig_size:.2f} MB → {new_size:.2f} MB ({abs(reduction):.2f}% larger)")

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
        print("Usage: python encoding_script.py <input_directory> <target_directory> <preset> <sort_order> [watch]")
        print("Sort order: 'a' for ascending, 'd' for descending")
        print("Watch mode (optional): 'true' or 'false'")
        sys.exit(1)

    input_dir = sys.argv[1]
    target_dir = sys.argv[2]
    preset = sys.argv[3]
    sort_order = sys.argv[4]
    watch_mode = len(sys.argv) == 6 and sys.argv[5].lower() == 'true'

    log_file = os.path.join(input_dir, "encoding_log.txt")
    main(input_dir, target_dir, preset, log_file, sort_order, watch_mode)
