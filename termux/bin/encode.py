import os
import sys
import subprocess
import time
import threading
from shutil import copy2
from rich.console import Console


def tail_log_file(log_file, stop_event, progress_var, current_file_index, total_files):
    """Function to read the log file and print new lines to the console that start with 'Encoding:'."""
    with open(log_file, 'r') as log:
        log.seek(0, os.SEEK_END)  # Move the pointer to the end of the file
        while not stop_event.is_set():
            line = log.readline()
            if line:
                # Print lines that start with 'Encoding:'
                if line.startswith("Encoding:"):
                    # Print the current file name with the fraction
                    print(f"{line.strip()} (File {current_file_index}/{total_files})")  # Print new log lines
                    # Extract the percentage from the line
                    parts = line.split(',')
                    if len(parts) > 0:
                        percent_part = parts[0]
                        percent = percent_part.split()[2].strip('%')
                        if percent.isdigit():
                            progress_var[0] = int(percent)  # Update the shared progress variable
                    # Remove the line from the log file
                    with open(log_file, 'r+') as log_write:
                        log_write.seek(0)
                        lines = log_write.readlines()
                        log_write.seek(0)
                        log_write.writelines(lines[1:])  # Write back all lines except the first one
                        log_write.truncate()  # Truncate the file to the new size
            else:
                time.sleep(0.5)  # Sleep briefly to avoid busy waiting


def format_size_mb(size_bytes):
    """Helper to convert bytes to MB with 2 decimals."""
    return size_bytes / (1024 * 1024)


def main(input_dir, target_dir, preset, log_file, sort_order):
    # Create target directory if it doesn't exist
    os.makedirs(target_dir, exist_ok=True)

    # Empty the log file before starting
    open(log_file, 'w').close()

    completed_outputs = []  # List to store completed outputs
    current_output_file = None  # Track current output file for cleanup on interrupt

    while True:
        # Get the total number of video files to encode
        video_extensions = (
            '.mp4', '.mkv', '.avi', '.mov', '.flv', '.wmv', '.webm', '.m4v', '.ts'
        )
        video_files = [
            f for f in os.listdir(input_dir)
            if f.lower().endswith(video_extensions) and os.path.isfile(os.path.join(input_dir, f))
        ]

        # If no video files are found, break the loop
        if not video_files:
            console.log("[yellow]No more video files to process. Exiting...[/yellow]")
            break

        # Sort video files by file size based on the specified order
        reverse_order = sort_order.lower() == 'd'
        video_files.sort(key=lambda f: os.path.getsize(os.path.join(input_dir, f)), reverse=reverse_order)

        total_files = len(video_files)  # Update total_files to the number of video files found

        # Create a stop event for the log tailing thread
        stop_event = threading.Event()
        progress_var = [0]  # Shared variable to hold the current progress percentage
        log_thread = threading.Thread(target=tail_log_file, args=(log_file, stop_event, progress_var, 0, total_files))
        log_thread.start()

        # Initialize Rich Console
        console = Console()

        try:
            # Start processing files
            for index, source_file in enumerate(video_files, start=1):
                source_path = os.path.join(input_dir, source_file)
                output_file = os.path.join(target_dir, f"{os.path.splitext(source_file)[0]}.mp4")
                current_output_file = output_file

                # Get input file size in bytes
                input_size = os.path.getsize(source_path)

                # Estimate output size limit - assume output must not be larger than input
                estimated_output_size_limit = input_size  # same as input size

                # If estimated output size is bigger skip (simple heuristic)
                if estimated_output_size_limit > input_size:
                    console.log(f"[yellow]Skipping {source_file}: estimated output file would be larger than input. Skipping encoding.[/yellow]")
                    continue

                # Start timing
                start_time = time.time()

                # Run HandBrakeCLI to encode the video with the specified preset
                try:
                    with open(log_file, 'a') as log:
                        # Start the encoding process
                        process = subprocess.Popen(
                            ["gamemoderun", "flatpak", "run", "--command=HandBrakeCLI", "fr.handbrake.ghb",
                             "-i", source_path, "-o", output_file, "--preset", preset],
                            stdout=log,
                            stderr=log
                        )

                        # Set maximum priority for the process and its children
                        os.system(f"sudo renice -n -20 -p {process.pid}")

                        # Wait for the process to complete
                        process.wait()

                    # Update the log thread with the current file index
                    log_thread = threading.Thread(target=tail_log_file, args=(log_file, stop_event, progress_var, index, total_files))
                    log_thread.start()

                    if os.path.isfile(output_file):
                        # Check if the output file is valid
                        if subprocess.run(["ffprobe", output_file], stdout=subprocess.PIPE, stderr=subprocess.PIPE).returncode == 0:
                            # Get output file size
                            output_size = os.path.getsize(output_file)
                            # Calculate size difference and reduction percentage
                            size_diff = input_size - output_size
                            size_diff_mb = format_size_mb(size_diff)
                            input_size_mb = format_size_mb(input_size)
                            output_size_mb = format_size_mb(output_size)
                            reduction_pct = (size_diff / input_size) * 100 if input_size else 0

                            # Always delete source file if output smaller
                            if output_size < input_size:
                                os.remove(source_path)  # Delete source file if output smaller
                            else:
                                # Output not smaller, delete output and copy input to target
                                try:
                                    os.remove(output_file)
                                except Exception as e:
                                    console.log(f"[red]Failed to delete output file {output_file}: {e}[/red]")
                                try:
                                    copy2(source_path, output_file)
                                    console.log(f"[yellow]Warning: Output file was larger or equal to input. Replaced output with input copy for {source_file}.[/yellow]")
                                except Exception as e:
                                    console.log(f"[red]Failed to copy input file to output location {source_file}: {e}[/red]")

                            completed_outputs.append((source_file, input_size_mb, output_size_mb, reduction_pct))

                            # Calculate elapsed time and estimated remaining time
                            elapsed_time = time.time() - start_time
                            estimated_time = (elapsed_time * total_files / index) - elapsed_time
                            remaining_time = time.strftime('%H:%M:%S', time.gmtime(estimated_time))

                            console.log(f"[green]Encoding {source_file} completed! Remaining time: {remaining_time} ({index}/{total_files})[/green]")
                            console.log(f"[green]Original Size: {input_size_mb:.2f} MB | Output Size: {output_size_mb:.2f} MB | Reduction: {size_diff_mb:.2f} MB ({reduction_pct:.2f}%) [/green]")
                        else:
                            console.log(f"[red]Output file for {source_file} exists but is corrupted. Source file not deleted.[/red]")
                    else:
                        console.log(f"[red]Output file for {source_file} does not exist. Source file not deleted.[/red]")

                except subprocess.CalledProcessError:
                    console.log(f"[red]Encoding failed for {source_file}. Source file not deleted.[/red]")

        except KeyboardInterrupt:
            console.log("[yellow]Process interrupted, deleting incomplete output file...[/yellow]")
            if current_output_file and os.path.isfile(current_output_file):
                try:
                    os.remove(current_output_file)
                    console.log(f"[yellow]Deleted incomplete output file: {current_output_file}[/yellow]")
                except Exception as e:
                    console.log(f"[red]Failed to delete incomplete output file: {e}[/red]")

        finally:
            # Stop the log tailing thread
            stop_event.set()
            log_thread.join()

            # Print completed outputs
            console.log("[bold green]Completed Outputs:[/bold green]")
            for file, orig_size, new_size, reduction in completed_outputs:
                console.log(f"{file}: Original Size: {orig_size:.2f} MB, New Size: {new_size:.2f} MB, Reduction: {reduction:.2f}%")

            # Final message
            console.log(f"[bold green]Encoding process completed. Total files processed: {total_files}[/bold green]")

if __name__ == "__main__":
    if len(sys.argv) != 5:
        print("Usage: python script.py <input_directory> <target_directory> <preset> <sort_order>")
        sys.exit(1)

    input_directory = sys.argv[1]
    target_directory = sys.argv[2]
    preset = sys.argv[3]
    sort_order = sys.argv[4]  # New parameter for sorting order

    # Define the log file path
    log_file_path = os.path.join(input_directory, "encoding_log.txt")

    main(input_directory, target_directory, preset, log_file_path, sort_order)

