import os
import sys
import subprocess
import time
import threading
import json
from rich.console import Console

console = Console()

# Hardcoded input and output directories
INPUT_DIR = os.path.expanduser("$HOME/video-processing/input")
OUTPUT_DIR = os.path.expanduser("$HOME/video-processing/output")

def is_file_in_use(file_path):
    """Check if a file is currently in use by trying to open it exclusively."""
    try:
        with open(file_path, 'r+'):
            return False
    except IOError:
        return True

def tail_log_file(log_file, stop_event, progress_var, current_file_index, total_files):
    while not stop_event.is_set():
        if not os.path.exists(log_file):
            time.sleep(0.5)
            continue
        with open(log_file, 'r') as log:
            log.seek(0, os.SEEK_END)
            while not stop_event.is_set():
                line = log.readline()
                if line:
                    if line.startswith("Encoding:"):
                        print(f"{line.strip()} (File {current_file_index}/{total_files})")
                        parts = line.split(',')
                        if len(parts) > 0:
                            percent_part = parts[0]
                            percent = percent_part.split()[2].strip('%')
                            if percent.isdigit():
                                progress_var[0] = int(percent)
                    with open(log_file, 'r+') as log_write:
                        log_write.seek(0)
                        lines = log_write.readlines()
                        log_write.seek(0)
                        log_write.writelines(lines[1:])
                        log_write.truncate()
                else:
                    time.sleep(0.5)

def monitor_output_size(process, input_size, output_file, stop_event, exceeded_flag):
    while not stop_event.is_set() and process.poll() is None:
        if os.path.isfile(output_file):
            output_size = os.path.getsize(output_file)
            if output_size > input_size:
                console.print("[red]Output file size exceeded input size. Terminating encoding process...[/red]")
                process.terminate()
                exceeded_flag[0] = True
                break
        time.sleep(1)

def format_size_mb(size_bytes):
    return size_bytes / (1024 * 1024)

def cleanup_local_files(local_dir):
    """Cleanup lingering files in local directories."""
    try:
        for f in os.listdir(local_dir):
            file_path = os.path.join(local_dir, f)
            if os.path.isfile(file_path):
                os.remove(file_path)
    except Exception as e:
        console.print(f"[yellow]Cleanup warning: {e}[/yellow]")

def get_video_resolution(file_path):
    """Get the resolution of the video using ffprobe."""
    try:
        ffprobe_result = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", file_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True
        )
        if ffprobe_result.returncode == 0:
            resolution = ffprobe_result.stdout.strip().split(',')
            return int(resolution[0]), int(resolution[1])  # width, height
    except Exception as e:
        console.print(f"[red]Error getting video resolution: {e}[/red]")
    return None

def process_video_files(file_list, log_file, index, total_files):
    """Process a list of video files through the encoding pipeline."""
    stop_event = threading.Event()
    progress_var = [0]
    exceeded_flag = [False]

    for source_file in file_list:
        source_path = os.path.join(INPUT_DIR, source_file)
        output_filename = f"{os.path.splitext(source_file)[0]}.mp4"
        output_file = os.path.join(OUTPUT_DIR, output_filename)
        input_size = os.path.getsize(source_path)

        # Determine the appropriate preset based on resolution
        resolution = get_video_resolution(source_path)
        if resolution:
            width, height = resolution
            if height <= 480:
                used_preset = "Fast 480p30"
            else:
                used_preset = "Very Fast 480p30"
        else:
            console.print("[red]Could not determine video resolution, using default preset.[/red]")
            used_preset = "Very Fast 480p30"  # Default preset if resolution cannot be determined

        console.print(f"[bold cyan]Processing ({index}/{total_files}) {source_file} with preset '{used_preset}'[/bold cyan]")
        console.print(f"[cyan]Original: {format_size_mb(input_size):.2f} MB[/cyan]")

        # Start log tailing thread
        log_thread = threading.Thread(
            target=tail_log_file,
            args=(log_file, stop_event, progress_var, index, total_files)
        )
        log_thread.start()

        # Start HandBrake encoding
        with open(log_file, 'a') as log:
            process = subprocess.Popen(
                ["gamemoderun", "flatpak", "run", "--command=HandBrakeCLI", "fr.handbrake.ghb",
                 "-i", source_path, "-o", output_file, "--preset", used_preset],
                stdout=log,
                stderr=log,
            )

            # Apply priority adjustment
            os.system(f"sudo renice -n -20 -p {process.pid}")

            # Start size monitoring thread
            monitor_thread = threading.Thread(
                target=monitor_output_size,
                args=(process, input_size, output_file, stop_event, exceeded_flag)
            )
            monitor_thread.start()

            # Wait for process completion
            while process.poll() is None:
                time.sleep(0.1)

            # Signal threads to stop and join them
            stop_event.set()
            log_thread.join(timeout=5)
            monitor_thread.join(timeout=5)

        # Post-encoding checks
        if exceeded_flag[0]:
            console.print("[yellow]Encoding aborted: Output exceeded input size[/yellow]")
            if os.path.exists(output_file):
                os.remove(output_file)
            console.print("[yellow]Moving original to output[/yellow]")
            os.rename(source_path, output_file)
            continue

        # Verify output file
        if not os.path.exists(output_file):
            console.print("[red]Encoding failed - no output file created[/red]")
            continue

        ffprobe_check = subprocess.run(["ffprobe", output_file], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if ffprobe_check.returncode != 0:
            console.print("[red]Invalid output file detected[/red]")
            continue

        # Final output size check
        output_size = os.path.getsize(output_file)
        if output_size >= input_size:
            console.print("[yellow]Insufficient compression - keeping original[/yellow]")
            os.remove(output_file)
            os.rename(source_path, output_file)
            continue

        # Completion stats
        console.print(f"[green]Compressed: {format_size_mb(output_size):.2f} MB ({format_size_mb(input_size - output_size):.2f} MB savings)[/green]")
        return True

def get_remote_destination(remote_dir):
    """Prompt user for remote destination if not provided."""
    while True:
        console.print("[bold yellow]Target remote destination folder was not provided[/bold yellow]")
        console.print("[yellow]Would you like to use the default 'Compressed' subfolder? (y/n)[/yellow]")
        choice = input().strip().lower()

        if choice == 'y':
            return f"{remote_dir.rstrip('/')}/Compressed/"
        elif choice == 'n':
            console.print("[yellow]Please enter the full remote destination path (e.g., remote:path/to/destination):[/yellow]")
            destination = input().strip()
            if destination and ':' in destination:
                return destination.rstrip('/') + '/'
            console.print("[red]Invalid remote path format. Must include ':' separator.[/red]")
        else:
            console.print("[red]Please enter 'y' or 'n'[/red]")

def main(remote_dir, preset, sort_order, target_remote_dir=None, watch_mode=False):
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    os.makedirs(INPUT_DIR, exist_ok=True)

    # Determine if the input is a remote path or local path
    is_remote = ':' in remote_dir

    # Handle target remote destination
    if is_remote and not target_remote_dir:
        target_remote_dir = f"{remote_dir.rstrip('/')}/Compressed/"
    elif not is_remote and not target_remote_dir:
        target_remote_dir = get_remote_destination(remote_dir)
        if not target_remote_dir:
            console.print("[red]Aborting: No valid target remote destination provided[/red]")
            return

    # Ensure the target remote directory exists
    if target_remote_dir and ':' in target_remote_dir:
        mkdir_result = subprocess.run(["rclone", "mkdir", target_remote_dir], capture_output=True, text=True)
        if mkdir_result.returncode != 0 and "directory already exists" not in mkdir_result.stderr:
            console.print(f"[yellow]Warning: Could not create remote destination directory: {mkdir_result.stderr}[/yellow]")

    while True:
        # Get list of files
        console.print("[blue]Fetching file list...[/blue]")

        if is_remote:
            list_result = subprocess.run(
                ["rclone", "lsjson", remote_dir],
                capture_output=True,
                text=True
            )
        else:
            try:
                files = []
                for f in os.listdir(INPUT_DIR):
                    full_path = os.path.join(INPUT_DIR, f)
                    if os.path.isfile(full_path):
                        files.append({
                            "Path": f,
                            "Size": os.path.getsize(full_path),
                            "IsDir": False
                        })
                list_result = subprocess.CompletedProcess(
                    args=[],
                    returncode=0,
                    stdout=json.dumps(files),
                    stderr=''
                )
            except Exception as e:
                console.print(f"[red]Error listing local files: {e}[/red]")
                if not watch_mode:
                    break
                time.sleep(30)
                continue

        if list_result.returncode != 0:
            console.print(f"[red]Failed to list files: {list_result.stderr}[/red]")
            if not watch_mode:
                break
            time.sleep(30)
            continue

        try:
            files = json.loads(list_result.stdout)
            video_extensions = ('.mp4', '.mkv', '.avi', '.mov', '.flv', '.wmv', '.webm', '.m4v', '.ts')
            video_files = [
                f['Path'] for f in files
                if isinstance(f, dict) and not f.get('IsDir', True) and
                os.path.splitext(f.get('Path', ''))[1].lower() in video_extensions
            ]
        except Exception as e:
            console.print(f"[red]Error parsing files: {e}[/red]")
            if not watch_mode:
                break
            time.sleep(30)
            continue

        if not video_files:
            console.print("[yellow]No video files found to process[/yellow]")
            if not watch_mode:
                break
            time.sleep(30)
            continue

        # Sort files by size
        reverse_order = (sort_order.lower() == 'd')
        size_map = {f['Path']: f['Size'] for f in files if isinstance(f, dict) and 'Path' in f and 'Size' in f}
        video_files.sort(key=lambda x: size_map.get(x, 0), reverse=reverse_order)
        total_files = len(video_files)

        log_file_path = os.path.join(INPUT_DIR, "encoding_log.txt")
        open(log_file_path, 'w').close()
        console.print(f"[blue]Found {total_files} video files to process[/blue]")

        if is_remote:
            # Process remote files by downloading first
            for index, source_file in enumerate(video_files, start=1):
                # Clear local directory before downloading new file
                cleanup_local_files(INPUT_DIR)

                # Download remote file with real-time output
                remote_file_path = f"{remote_dir.rstrip('/')}/{source_file}"
                console.print(f"[bold blue]Downloading {source_file}...[/bold blue]")
                try:
                    with subprocess.Popen(
                        ["rclone", "copyto", "--progress", remote_file_path, os.path.join(INPUT_DIR, source_file)],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        text=True,
                        bufsize=1,
                        universal_newlines=True
                    ) as download_process:
                        for line in download_process.stdout:
                            console.print(line.strip())

                        download_process.wait()

                        if download_process.returncode != 0:
                            console.print(f"[red]Download failed: {source_file}[/red]")
                            cleanup_local_files(INPUT_DIR)
                            continue
                except Exception as e:
                    console.print(f"[red]Download error: {e}[/red]")
                    cleanup_local_files(INPUT_DIR)
                    continue

                # Process the downloaded file
                success = process_video_files(
                    [source_file], log_file_path, index, total_files
                )

                # Upload to remote if successful
                if success:
                    output_filename = f"{os.path.splitext(source_file)[0]}.mp4"
                    output_file = os.path.join(OUTPUT_DIR, output_filename)

                    console.print("[bold blue]Uploading to remote...[/bold blue]")
                    try:
                        with subprocess.Popen(
                            ["rclone", "copyto", "--progress", output_file, f"{target_remote_dir.rstrip('/')}/{output_filename}"],
                            stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT,
                            text=True,
                            bufsize=1,
                            universal_newlines=True
                        ) as upload_process:
                            for line in upload_process.stdout:
                                console.print(line.strip())

                            upload_process.wait()

                            if upload_process.returncode != 0:
                                console.print(f"[red]Upload failed: {upload_process.stderr}[/red]")
                            else:
                                # Cleanup remote original
                                console.print("[blue]Cleaning up remote original...[/blue]")
                                delete_result = subprocess.run(
                                    ["rclone", "delete", "--progress", remote_file_path],
                                    stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE,
                                    text=True
                                )

                                if delete_result.returncode != 0:
                                    console.print(f"[yellow]Warning: Failed to delete original - {delete_result.stderr}[/yellow]")
                    except Exception as e:
                        console.print(f"[red]Upload error: {e}[/red]")

                # Cleanup local files
                cleanup_local_files(INPUT_DIR)
        else:
            # Process local files directly
            for index, source_file in enumerate(video_files, start=1):
                cleanup_local_files(INPUT_DIR)
                os.makedirs(INPUT_DIR, exist_ok=True)

                # Create symlink to avoid copying large files
                source_path = os.path.join(INPUT_DIR, source_file)
                link_path = os.path.join(INPUT_DIR, source_file)

                try:
                    os.symlink(source_path, link_path)
                except FileExistsError:
                    os.remove(link_path)
                    os.symlink(source_path, link_path)

                # Process the file
                success = process_video_files(
                    [source_file], log_file_path, index, total_files
                )

                # Upload compressed file to remote destination
                if success:
                    output_filename = f"{os.path.splitext(source_file)[0]}.mp4"
                    output_file = os.path.join(OUTPUT_DIR, output_filename)

                    console.print("[bold blue]Uploading to remote destination...[/bold blue]")
                    try:
                        with subprocess.Popen(
                            ["rclone", "copyto", "--progress", output_file, f"{target_remote_dir.rstrip('/')}/{output_filename}"],
                            stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT,
                            text=True,
                            bufsize=1,
                            universal_newlines=True
                        ) as upload_process:
                            for line in upload_process.stdout:
                                console.print(line.strip())

                            upload_process.wait()

                            if upload_process.returncode != 0:
                                console.print(f"[red]Upload failed: {upload_process.stderr}[/red]")
                    except Exception as e:
                        console.print(f"[red]Upload error: {e}[/red]")

                # Cleanup
                if os.path.exists(link_path):
                    os.remove(link_path)
                cleanup_local_files(INPUT_DIR)

        if not watch_mode:
            break
        console.print("[blue]Waiting before next check...[/blue]")
        time.sleep(30)

if __name__ == "__main__":
    if len(sys.argv) < 4 or len(sys.argv) > 6:
        print("Usage: python encodeRclone.py <remote_directory> <preset> <sort_order> [target_remote_dir] [watch]")
        print("  sort_order: 'a' for ascending, 'd' for descending")
        print("  target_remote_dir (optional): Remote destination for compressed files")
        print("  watch (optional): 'true' or 'false' (default false)")
        sys.exit(1)

    remote_directory = sys.argv[1]
    preset = sys.argv[2]
    sort_order = sys.argv[3]

    # Parse optional arguments
    target_remote_directory = None
    watch_mode = False

    if len(sys.argv) >= 5:
        if sys.argv[4].lower() in ['true', 'false']:
            watch_mode = sys.argv[4].lower() == 'true'
        else:
            target_remote_directory = sys.argv[4]

    if len(sys.argv) == 6:
        watch_mode = sys.argv[5].lower() == 'true'

    try:
        main(remote_directory, preset, sort_order, target_remote_directory, watch_mode)
    except KeyboardInterrupt:
        console.print("\n[blue]Script interrupted by user[/blue]")
    except Exception as e:
        console.print(f"[red]Fatal error: {e}[/red]")
