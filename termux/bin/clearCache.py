import os
import subprocess
import shutil
import time
from datetime import datetime
import sys

# Configuration
CACHE_DIRS = ["/data/user/0", "/storage/emulated/0/Android/data"]
THUMBNAIL_ROOT = "/sdcard"
LOG_DIR = "/sdcard/.logs"
LOG_FILE = os.path.join(LOG_DIR, "cache_clean.log")
TMPDIR = os.getenv("TMPDIR")
MAX_AGE_DAYS = 2
ADDITIONAL_ANDROID_PATHS = [
    "/data/user/0/com.spotify.music/files/spotifycache/Storage"
]

subprocess.run(['touch', '/data/local/tmp/last_cache_cleaning'])
# Parse flags
args = sys.argv[1:]
flags = set()
for arg in args:
    if arg.startswith("-") and not arg.startswith("--"):
        flags.update(f"-{c}" for c in arg[1:])
    else:
        flags.add(arg)

DRY_RUN = "--dry-run" in flags
VERBOSE = "--verbose" in flags or "-v" in flags
CLEAN_ANDROID = "--android" in flags or "-a" in flags
CLEAN_TERMUX = "--termux" in flags or "-t" in flags
CLEAN_CHROOT = "--chroot" in flags or "-c" in flags
CLEAN_ALL = "--all" in flags or "-x" in flags

if CLEAN_ALL:
    CLEAN_ANDROID = CLEAN_TERMUX = CLEAN_CHROOT = True

if "--help" in flags or "-h" in flags:
    print("""
Usage: cache_clean.py [options]

Options:
  --android, -a     Clean Android app caches
  --termux, -t      Clean Termux cache folders
  --chroot, -c      Run BleachBit in Ubuntu chroot (with and without sudo)
  --all, -x         Clean all targets
  --dry-run         Preview actions without deleting files
  --verbose, -v     Print detailed logs
  --help, -h        Show this help message
""")
    sys.exit(0)

# Timestamped log
timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
current_log = f"{LOG_FILE}.{timestamp}"

# Totals
android_cleaned = 0.0
termux_cleaned = 0.0
bleachbit_cleaned = 0.0

def log(message, always_print=False):
    with open(current_log, "a") as f:
        f.write(f"[{datetime.now()}] {message}\n")
    if VERBOSE or always_print:
        print(message)

def clean_directory(path, exclude=None):
    total = 0.0
    if not os.path.isdir(path):
        return 0.0
    for root, dirs, files in os.walk(path):
        for name in files:
            file_path = os.path.join(root, name)
            if exclude and exclude in file_path:
                continue
            try:
                size = os.path.getsize(file_path) / (1024 * 1024)
                if not DRY_RUN:
                    os.remove(file_path)
                total += size
            except Exception:
                continue
    return total

# Android cleanup
if CLEAN_ANDROID:
    log("Cleaning Android cache folders")
    for base_dir in CACHE_DIRS:
        for root, dirs, _ in os.walk(base_dir):
            for d in dirs:
                if d == "cache":
                    cache_path = os.path.join(root, d)
                    android_cleaned += clean_directory(cache_path)

    for root, dirs, _ in os.walk(THUMBNAIL_ROOT):
        for d in dirs:
            if d == ".thumbnails":
                thumb_path = os.path.join(root, d)
                android_cleaned += clean_directory(thumb_path)
                
    telegram_base = "/storage/data/org.telegram.messenger/files/Telegram"
    telegram_subdirs = [
        "Telegram Video", "Telegram Images", "Telegram Audio",
        "Telegram Documents", "Telegram Stories", "Telegram Files"
    ]
    
    for subdir in telegram_subdirs:
        path = os.path.join(telegram_base, subdir)
        if os.path.isdir(path):
            android_cleaned += clean_directory(path)
            
    telegram0_base = "/storage/emulated/0/Android/data/org.telegram.messenger/files/Telegram"
    telegram0_subdirs = [
        "Telegram Video", "Telegram Images", "Telegram Audio",
        "Telegram Documents", "Telegram Stories", "Telegram Files"
    ]
    
    for subdir in telegram0_subdirs:
        path = os.path.join(telegram0_base, subdir)
        if os.path.isdir(path):
            android_cleaned += clean_directory(path)
    
    # Additional Android paths cleanup
    for extra_path in ADDITIONAL_ANDROID_PATHS:
        if os.path.isdir(extra_path):
            android_cleaned += clean_directory(extra_path)

# Termux cleanup
if CLEAN_TERMUX:
    log("Cleaning Termux folders")
    if TMPDIR and os.path.isdir(TMPDIR):
        termux_cleaned += clean_directory(TMPDIR)

    termux_cache = "/data/user/0/com.termux/files/home/.cache"
    if os.path.isdir(termux_cache):
        termux_cleaned += clean_directory(termux_cache, exclude="antidote")

    suroot_cache = "/data/user/0/com.termux/files/home/.suroot/.cache"
    if os.path.isdir(suroot_cache):
        termux_cleaned += clean_directory(suroot_cache, exclude="antidote")

# Chroot cleanup
if CLEAN_CHROOT:
    log("Running BleachBit in Ubuntu")

    # Run with sudo
    ubuntu_cmd_sudo = (
        '/data/user/0/com.termux/files/home/.local/bin/start-ubuntu -c "sudo bleachbit '
        + ('--preview' if DRY_RUN else '-c') + ' --preset"'
    )

    # Run without sudo
    ubuntu_cmd_nosudo = (
        '/data/user/0/com.termux/files/home/.local/bin/start-ubuntu -c "bleachbit '
        + ('--preview' if DRY_RUN else '-c') + ' --preset"'
    )

    for cmd_label, cmd in [("sudo", ubuntu_cmd_sudo), ("no sudo", ubuntu_cmd_nosudo)]:
        try:
            output = subprocess.check_output(cmd, shell=True, stderr=subprocess.STDOUT).decode()
            if DRY_RUN:
                log(f"[DRY RUN] BleachBit preview completed ({cmd_label})")
            else:
                import re
                match = re.search(r'Disk space recovered: ([0-9.]+)MB', output)
                if match:
                    cleaned = float(match.group(1))
                    bleachbit_cleaned += cleaned
                    log(f"BleachBit cleaned {cleaned:.1f} MB in Ubuntu session ({cmd_label})")
                else:
                    log(f"BleachBit run completed ({cmd_label}), but no disk space recovered")
        except Exception as e:
            log(f"BleachBit execution failed ({cmd_label}): {e}")

# Final summary
total_cleaned = android_cleaned + termux_cleaned + bleachbit_cleaned
log(f"Android folders cleaned: {android_cleaned:.1f} MB", always_print=True)
log(f"Termux folders cleaned: {termux_cleaned:.1f} MB", always_print=True)
log(f"BleachBit cleaned: {bleachbit_cleaned:.1f} MB", always_print=True)
log(f"Total cleaned: {total_cleaned:.1f} MB", always_print=True)
log(f"Cleanup complete (dry-run: {DRY_RUN})", always_print=True)

