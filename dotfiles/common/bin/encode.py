#!/usr/bin/env python3
# filepath: encode.py
import os
from pathlib import Path
import sys
import subprocess
import shutil
import concurrent.futures
import argparse
import time
import tempfile
import json
import hashlib
from rich.console import Console
from rich.progress import Progress, BarColumn, TimeRemainingColumn, TextColumn, SpinnerColumn
from rich.table import Table

def is_termux():
    return "com.termux" in os.environ.get("PREFIX", "")

def command_exists(cmd):
    return shutil.which(cmd) is not None

def find_handbrake_cmd():
    for name in ("HandBrakeCLI", "handbrake-cli"):
        if command_exists(name):
            return [name]
    if command_exists("flatpak"):
        return ["flatpak", "run", "--command=HandBrakeCLI", "fr.handbrake.ghb"]
    if is_termux():
        return ["HandBrakeCLI"]
    return None

def get_video_resolution(file_path):
    """Return WxH string using ffprobe, or None."""
    try:
        result = subprocess.run(
            ["ffprobe", file_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True
        )
        for line in result.stderr.splitlines():
            if "Video:" in line:
                for part in line.split(","):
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

def resolve_preset(preset, source_path, console):
    """Auto-resolve certain shorthand presets into real HandBrake presets."""
    if preset in ["480", "480p", "480p30"]:
        resolution = get_video_resolution(source_path)
        if resolution:
            try:
                _, h_str = resolution.split("x")
                h = int(h_str)
                chosen = "Fast 480p30" if h <= 480 else "Very Fast 480p30"
                console.log(f"[blue]Preset auto-chosen: {chosen}[/blue]")
                return chosen
            except Exception:
                pass
    return preset

def truncate_filename(name, max_len=20):
    if len(name) > max_len:
        return name[:max_len-3] + "..."
    return name

def run_handbrake_cli(source_path, output_file, preset, console: Console,
                      progress, task_id, overall_task, all_tasks, shared_stats,
                      live_stats=False, verbose=False):
    base_cmd = find_handbrake_cmd()
    if base_cmd is None:
        msg = "HandBrakeCLI not found. Install HandBrakeCLI or run via flatpak."
        console.print(f"[red]{msg}[/red]")
        return 127

    hb_cmd = base_cmd + ["-i", source_path, "-o", output_file, "--preset", preset]
    try:
        process = subprocess.Popen(
            hb_cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            universal_newlines=True,
            bufsize=1,
        )
    except Exception as e:
        console.print(f"[red]Error launching HandBrakeCLI: {e}[/red]")
        return 1

    for raw_line in process.stdout:
        line = raw_line.rstrip("\n")
        if verbose:
            console.log(f"[dim]{line}[/dim]")

        if "Encoding:" in line and "%" in line:
            try:
                percent_str = line.split("%")[0].split()[-1]
                percent = float(percent_str)
            except Exception:
                percent = None

            fps_val, eta_val = "0.0", "--:--:--"
            if "fps" in line:
                try:
                    fps_val = line.split("fps")[0].split()[-1]
                except Exception:
                    pass
            if "ETA" in line:
                try:
                    eta_val = line.split("ETA")[-1].strip()
                except Exception:
                    pass

            if percent is not None:
                progress.update(task_id, completed=percent, fps=fps_val, eta=eta_val)
                all_tasks[task_id]["progress"] = percent
                all_tasks[task_id]["fps"] = float(fps_val) if fps_val.replace(".", "", 1).isdigit() else 0.0
                all_tasks[task_id]["eta"] = eta_val

                total_size = sum(info["size"] for info in all_tasks.values()) or 1
                weighted_progress = sum(info["size"] * info["progress"] for info in all_tasks.values()) / total_size
                fps_sum = sum(info["fps"] for info in all_tasks.values())

                saved_str = ""
                if live_stats:
                    saved_mb = shared_stats["saved_mb"]
                    saved_str = f"• Saved {saved_mb:.1f} MB"

                progress.update(overall_task, completed=weighted_progress,
                                fps=f"{fps_sum:.1f}", eta=eta_val, saved=saved_str)
    process.wait()
    if process.returncode == 0:
        try:
            progress.update(task_id, completed=100, fps="0.0", eta="00:00:00")
        except Exception:
            pass
    return process.returncode

def format_size_mb(size_bytes):
    return size_bytes / (1024 * 1024)

def _failure_marker(source_path: str) -> str:
    source = Path(source_path)
    marker_dir = source.parent / ".dotcli-encode-failed"
    marker_dir.mkdir(exist_ok=True)
    return str(marker_dir / (source.name + ".json"))


def _mark_failure(source_path: str, reason: str) -> None:
    st = os.stat(source_path)
    marker = _failure_marker(source_path)
    payload = {"size": st.st_size, "mtime_ns": st.st_mtime_ns, "reason": reason}
    fd,tmp=tempfile.mkstemp(prefix=".encode-failed.",suffix=".tmp",dir=os.path.dirname(marker)); os.close(fd)
    Path(tmp).write_text(json.dumps(payload),encoding="utf-8"); os.replace(tmp,marker)


def _is_terminal_failure(source_path: str) -> bool:
    marker = _failure_marker(source_path)
    if not os.path.isfile(marker): return False
    try:
        data=json.loads(Path(marker).read_text(encoding="utf-8")); st=os.stat(source_path)
        return data.get("size")==st.st_size and data.get("mtime_ns")==st.st_mtime_ns
    except Exception:
        return False


def _valid_media(path: str) -> bool:
    if not os.path.isfile(path) or os.path.getsize(path) <= 0:
        return False
    if shutil.which("ffprobe"):
        probe=subprocess.run(["ffprobe","-v","error","-show_entries","format=duration","-of","default=nw=1:nk=1",path],capture_output=True,text=True)
        if probe.returncode != 0:
            return False
        try: return float(probe.stdout.strip()) > 0
        except ValueError: return False
    return True

def handle_output_file(source_path, staged_output, final_output, input_size, shared_stats, live_stats):
    if not _valid_media(staged_output):
        return False, 0, 0, 0
    output_size = os.path.getsize(staged_output)
    in_mb, out_mb = format_size_mb(input_size), format_size_mb(output_size)
    if output_size >= input_size:
        os.remove(staged_output)
        _mark_failure(source_path, "encoded output was not smaller; original retained")
        return False, in_mb, out_mb, -((output_size-input_size)/input_size*100) if input_size else 0
    os.replace(staged_output, final_output)
    os.remove(source_path)
    try: os.remove(_failure_marker(source_path))
    except FileNotFoundError: pass
    if live_stats: shared_stats["saved_mb"] += max(0, in_mb-out_mb)
    return True, in_mb, out_mb, (1-output_size/input_size)*100

def encode_file(source_file, input_dir, target_dir, preset, console,
                progress, overall_task, all_tasks, shared_stats,
                live_stats=False, verbose=False, task_id=None):
    source_path = os.path.join(input_dir, source_file)
    if _is_terminal_failure(source_path):
        return False, 0, 0, 0, source_file
    final_output = os.path.join(target_dir, f"{os.path.splitext(source_file)[0]}.mp4")
    fd, staged_output = tempfile.mkstemp(prefix=f".{Path(final_output).name}.",suffix=".partial.mp4",dir=target_dir); os.close(fd); os.unlink(staged_output)
    input_size = os.path.getsize(source_path)
    preset_resolved = resolve_preset(preset, source_path, console)
    try:
        rc = run_handbrake_cli(source_path, staged_output, preset_resolved, console, progress, task_id, overall_task, all_tasks, shared_stats, live_stats=live_stats, verbose=verbose)
        if rc != 0:
            _mark_failure(source_path, f"HandBrake exited {rc}")
            return False, 0, 0, 0, source_file
        return handle_output_file(source_path, staged_output, final_output, input_size, shared_stats, live_stats) + (source_file,)
    finally:
        try: os.remove(staged_output)
        except FileNotFoundError: pass

def get_progress_columns(is_mobile=False):
    if is_mobile:
        return [
            SpinnerColumn(),
            TextColumn("[bold blue]{task.description}"),
            BarColumn(),
            "[progress.percentage]{task.percentage:>3.1f}%",
            TimeRemainingColumn(),
        ]
    else:
        return [
            SpinnerColumn(),
            TextColumn("[bold blue]{task.description}"),
            BarColumn(),
            "[progress.percentage]{task.percentage:>3.1f}%",
            TextColumn("• {task.fields[fps]} FPS"),
            TextColumn("• ETA {task.fields[eta]}"),
            TextColumn("{task.fields[saved]}"),
            TimeRemainingColumn(),
        ]

def process_directory(input_dir, target_dir, preset, sort_order,
                      max_workers, live_stats, verbose, console):
    os.makedirs(target_dir, exist_ok=True)
    video_exts = ('.mp4', '.mkv', '.avi', '.mov', '.flv', '.wmv', '.webm', '.m4v', '.ts')
    video_files = [
        f for f in os.listdir(input_dir)
        if f.lower().endswith(video_exts) and os.path.isfile(os.path.join(input_dir, f))
    ]
    reverse = sort_order.lower() == "d"
    video_files.sort(key=lambda f: os.path.getsize(os.path.join(input_dir, f)), reverse=reverse)

    completed = []

    is_mobile = is_termux()
    # max_width = min(console.size.width, 80)  # You can keep this for truncation logic if needed

    with Progress(
        *get_progress_columns(is_mobile),
        console=console,
        # width=max_width,  <-- REMOVE THIS line
    ) as progress:
        overall_task = progress.add_task("Overall", total=100, fps="0.0", eta="--:--:--", saved="")
        all_tasks, shared_stats = {}, {"saved_mb": 0.0}
        file_task_ids = {}
        for f in video_files:
            size = os.path.getsize(os.path.join(input_dir, f))
            tid = progress.add_task(truncate_filename(f), total=100, fps="0.0", eta="--:--:--", saved="")
            all_tasks[tid] = {"size": size, "progress": 0.0, "fps": 0.0, "eta": "--:--:--", "name": f}
            file_task_ids[f] = tid

        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [
                executor.submit(
                    encode_file, f, input_dir, target_dir, preset, console,
                    progress, overall_task, all_tasks, shared_stats,
                    live_stats, verbose, file_task_ids[f]
                )
                for f in video_files
            ]
            for future in concurrent.futures.as_completed(futures):
                success, in_mb, out_mb, change, src = future.result()
                if success:
                    completed.append((src, in_mb, out_mb, change))
                    console.print(f"[green]Done:[/green] {src} ({in_mb:.1f}MB -> {out_mb:.1f}MB)")
                else:
                    console.print(f"[red]Failed:[/red] {src}")

    return completed


def show_summary(completed, console, title="Encoding Summary"):
    if completed:
        table = Table(title=title)
        table.add_column("File")
        table.add_column("Original (MB)", justify="right")
        table.add_column("Output (MB)", justify="right")
        table.add_column("Change", justify="right")
        total_in, total_out = 0, 0
        for file, orig, new, change in completed:
            total_in += orig
            total_out += new
            display_name = truncate_filename(file)
            if change >= 0:
                table.add_row(display_name, f"{orig:.2f}", f"{new:.2f}", f"{change:.2f}% smaller")
            else:
                table.add_row(display_name, f"{orig:.2f}", f"{new:.2f}", f"{abs(change):.2f}% larger")
        total_change = ((total_in - total_out) / total_in * 100) if total_in else 0
        table.add_row("TOTAL", f"{total_in:.2f}", f"{total_out:.2f}",
                      f"{total_change:.2f}% smaller" if total_change >= 0 else f"{abs(total_change):.2f}% larger")
        console.print(table)

def main():
    parser = argparse.ArgumentParser(description="Batch encode videos with HandBrakeCLI")
    parser.add_argument("input_dir", help="Input directory")
    parser.add_argument("target_dir", help="Output directory")
    parser.add_argument("preset", help="HandBrake preset (e.g. 480p30)")
    parser.add_argument("sort_order", choices=["a", "d"], help="Sort order: a=asc, d=desc")
    parser.add_argument("--workers", type=int, default=2, help="Max worker threads")
    parser.add_argument("--live-stats", action="store_true", help="Show live saved MB stats")
    parser.add_argument("--watchdog", action="store_true", help="Keep scanning for new files (watch mode)")
    parser.add_argument("--verbose", action="store_true", help="Stream HandBrake output lines")
    args = parser.parse_args()
    input_real = Path(args.input_dir).expanduser().resolve()
    target_real = Path(args.target_dir).expanduser().resolve()
    if input_real == target_real:
        parser.error("input_dir and target_dir must differ")
    if args.workers < 1:
        parser.error("--workers must be >= 1")

    # Limit console width to terminal width or max 80
    max_width = 80
    try:
        import shutil
        term_width = shutil.get_terminal_size().columns
        max_width = min(term_width, 80)
    except Exception:
        pass

    console = Console(force_terminal=True, width=max_width)

    try:
        completed_all = []
        while True:
            completed = process_directory(args.input_dir, args.target_dir, args.preset,
                                          args.sort_order, args.workers,
                                          args.live_stats, args.verbose, console)
            completed_all.extend(completed)
            if not args.watchdog:
                break
            if not completed:
                console.log("[yellow]No files found, watching...[/yellow]")
                time.sleep(10)

        show_summary(completed_all, console)
    except KeyboardInterrupt:
        console.log("[yellow]Interrupted. Exiting.[/yellow]")
        show_summary(completed_all, console, title="Encoding Summary (Partial)")
        sys.exit(130)

if __name__ == "__main__":
    main()
