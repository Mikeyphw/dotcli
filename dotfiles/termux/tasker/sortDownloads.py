#!/data/data/com.termux/files/usr/bin/env python3
# /sdcard/.tmp/tasker/dl-sorter/queue_manager.py

import os
import sys
import time
import json
import subprocess
import logging
from pathlib import Path

BASE_DIR = Path("/sdcard/.tmp/tasker/dl-sorter")
WAITING_QUEUE = BASE_DIR / "waiting_queue.txt"
PROCESSING_QUEUE = BASE_DIR / "processing_queue.txt"
NOTIFICATIONS = BASE_DIR / "notifications.json"
DEST_DIR = Path("/sdcard/Download")
OUTPUT_DIR = BASE_DIR / "output"

HOLD_TIME = 10
RETRY_DELAY = 5

LOCK_ON_HOLD = BASE_DIR / "on_hold.lock"
LOCK_PROCESS = BASE_DIR / "process.lock"

LOG_FILE = BASE_DIR / "queue_manager.log"
logging.basicConfig(
    filename=LOG_FILE,
    level=logging.DEBUG,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)

# ensure dirs/files
BASE_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
WAITING_QUEUE.touch(exist_ok=True)
PROCESSING_QUEUE.touch(exist_ok=True)
if not NOTIFICATIONS.exists():
    NOTIFICATIONS.write_text("{}")


def file_locked(path: Path) -> bool:
    try:
        subprocess.check_output(["lsof", str(path)], stderr=subprocess.DEVNULL)
        logging.debug(f"File is locked: {path}")
        return True
    except subprocess.CalledProcessError:
        return False
    except FileNotFoundError:
        logging.warning("lsof not available")
        return False


def read_json(path: Path):
    try:
        return json.loads(path.read_text())
    except Exception as e:
        logging.error(f"Failed to read JSON from {path}: {e}")
        return {}


def add_mode(file: str, event: str):
    logging.info(f"add_mode triggered for file: {file}, event: {event}")
    f = Path(file)

    if event in ["Deleted", "MovedFrom"]:
        logging.debug("Skipping event: Deleted or MovedFrom")
        return
    if f.is_dir() or not f.exists():
        logging.debug("Skipping non-existent or directory file")
        return

    with WAITING_QUEUE.open("a") as wq:
        wq.write(str(f) + "\n")
    logging.debug(f"File added to waiting queue: {f}")

    if not LOCK_ON_HOLD.exists():
        LOCK_ON_HOLD.write_text("locked")
        logging.info("Starting on_hold subprocess")
        subprocess.Popen([sys.executable, str(__file__), "on_hold"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def on_hold_mode():
    logging.info("on_hold_mode started")
    try:
        time.sleep(HOLD_TIME)

        files = sorted(set(WAITING_QUEUE.read_text().splitlines()))
        WAITING_QUEUE.write_text("")
        logging.debug(f"Files collected after hold: {files}")

        notifications = read_json(NOTIFICATIONS)
        with PROCESSING_QUEUE.open("w") as pq:
            for f in files:
                if not f:
                    continue
                bname = os.path.basename(f)
                if bname in notifications:
                    logging.debug(f"Skipping notified file: {bname}")
                    continue
                pq.write(f + "\n")
                logging.debug(f"File added to processing queue: {f}")

        if not LOCK_PROCESS.exists():
            LOCK_PROCESS.write_text("locked")
            logging.info("Starting process subprocess")
            subprocess.Popen([sys.executable, str(__file__), "process"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    finally:
        if LOCK_ON_HOLD.exists():
            LOCK_ON_HOLD.unlink()
            logging.debug("on_hold lock released")


def process_mode():
    logging.info("process_mode started")
    try:
        new_waiting = []

        with PROCESSING_QUEUE.open() as pq:
            for line in pq:
                f = Path(line.strip())
                if not f:
                    continue
                logging.debug(f"Processing file: {f}")
                success = handle_file(f)
                if not success:
                    logging.warning(f"File requeued due to failure: {f}")
                    new_waiting.append(str(f))

        PROCESSING_QUEUE.write_text("")
        if new_waiting:
            with WAITING_QUEUE.open("a") as wq:
                wq.write("\n".join(new_waiting) + "\n")
            logging.info(f"Requeued files: {new_waiting}")
    finally:
        if LOCK_PROCESS.exists():
            LOCK_PROCESS.unlink()
            logging.debug("process lock released")


def handle_file(file: Path) -> bool:
    logging.info(f"Handling file: {file}")
    if not file.exists():
        logging.warning(f"File does not exist: {file}")
        return True

    if file_locked(file):
        logging.warning(f"File is locked, retrying later: {file}")
        time.sleep(RETRY_DELAY)
        return False

    basename = file.name
    name, ext = os.path.splitext(basename)
    ext_lower = ext[1:].lower() if ext else ""

    categories = {
        "Documents": ["pdf", "doc", "docx", "txt", "odt", "xls", "xlsx", "ppt", "pptx"],
        "Compressed": ["zip", "rar", "tar", "gz", "7z", "bz2", "xz"],
        "Images": ["jpg", "jpeg", "png", "gif", "bmp", "webp", "tiff"],
        "Videos": ["mp4", "mkv", "avi", "mov", "flv", "wmv", "webm"],
        "Programs": ["exe", "apk", "msi", "deb", "rpm"],
        "Code": ["c", "cpp", "py", "java", "js", "ts", "html", "css", "go", "rb", "php", "sh"],
        "Music": ["mp3", "wav", "flac", "aac", "ogg", "m4a"],
    }
    target = "Others"
    for cat, exts in categories.items():
        if ext_lower in exts:
            target = cat
            break

    dest_dir = DEST_DIR / target
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = dest_dir / basename
    final_name = name

    if dest_path.exists():
        logging.info(f"File already exists: {dest_path}")
        dialog_json = BASE_DIR / "dialog.json"
        subprocess.run([
            "termux-dialog", "-t", "File exists",
            "-i", "Overwrite, Cancel, or Rename?"
        ], stdout=open(dialog_json, "w"))
        try:
            choice = json.loads(dialog_json.read_text()).get("text")
        except Exception as e:
            logging.error(f"Failed to read dialog choice: {e}")
            choice = None

        logging.info(f"User choice: {choice}")
        if choice == "Overwrite":
            file.replace(dest_path)
        elif choice == "Cancel":
            return True
        elif choice == "Rename":
            count = 1
            while (dest_dir / f"{name} ({count}){ext}").exists():
                count += 1
            final_name = f"{name} ({count})"
            dest_path = dest_dir / f"{final_name}{ext}"
            file.replace(dest_path)
        else:
            return True
    else:
        file.replace(dest_path)

    existing = list(OUTPUT_DIR.glob("file_*.json"))
    next_id = len(existing) + 1
    json_path = OUTPUT_DIR / f"file_{next_id}.json"
    summary = {
        "Filename": final_name,
        "Extension": ext_lower,
        "Folder": f"Download/{target}"
    }
    json_path.write_text(json.dumps(summary))
    logging.info(f"File processed and moved: {summary}")

    return True


if __name__ == "__main__":
    logging.info(f"Script started with args: {sys.argv}")
    if len(sys.argv) < 2:
        print("Usage: queue_manager.py {add <file> <event>|on_hold|process}")
        sys.exit(1)

    mode = sys.argv[1]
    if mode == "add" and len(sys.argv) >= 4:
        add_mode(sys.argv[2], sys.argv[3])
    elif mode == "on_hold":
        on_hold_mode()
    elif mode == "process":
        process_mode()
    else:
        print("Usage: queue_manager.py {add <file> <event>|on_hold|process}")
        logging.error("Invalid arguments provided")
