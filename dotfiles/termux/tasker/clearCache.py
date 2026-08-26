#!/data/data/com.termux/files/usr/bin/env python3
# FILE: clearCache.py

from __future__ import annotations

import argparse
import base64
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable


CACHE_DIRS = (
    Path("/data/user/0"),
    Path("/storage/emulated/0/Android/data"),
)
THUMBNAIL_ROOT = Path("/sdcard")
LOG_DIR = Path("/sdcard/.logs")
LOG_BASENAME = "cache_clean.log"
LAST_RUN_MARKER = Path("/data/local/tmp/last_cache_cleaning")

TERMUX_HOME = Path(os.environ.get("TERMUX__HOME") or os.environ.get("HOME") or "/data/user/0/com.termux/files/home")
TERMUX_CACHE_DIRS = (
    Path(os.environ.get("TMPDIR", "")),
    TERMUX_HOME / ".cache",
    TERMUX_HOME / ".suroot/.cache",
)
TERMUX_EXCLUDES = ("antidote",)

DEFAULT_CHROOT_NAME = os.environ.get("CACHE_CLEAN_CHROOT_NAME", "androidos")
CHROOTCTL_BIN = os.environ.get("CACHE_CLEAN_CHROOTCTL_BIN", "chrootctl")

ADDITIONAL_ANDROID_PATHS = (
    Path("/data/user/0/com.spotify.music/files/spotifycache/Storage"),
)

TELEGRAM_BASES = (
    Path("/storage/data/org.telegram.messenger/files/Telegram"),
    Path("/storage/emulated/0/Android/data/org.telegram.messenger/files/Telegram"),
)
TELEGRAM_SUBDIRS = (
    "Telegram Video",
    "Telegram Images",
    "Telegram Audio",
    "Telegram Documents",
    "Telegram Stories",
    "Telegram Files",
)

DEFAULT_AN_ICON = "android.resource://net.dinglisch.android.taskerm/hd_content_discard"
DEFAULT_AN_CATEGORY = "cache_clean"
DEFAULT_AN_GROUP = "cache_clean"
DEFAULT_AN_ID = "cache_clean"
DEFAULT_OPEN_LOG_COMMAND_PREFIX = "cache_clean_open_log"
ANDROID_APP_NAME_OVERRIDES = {
    "com.instagram.android": "Instagram",
    "com.spotify.music": "Spotify",
    "org.telegram.messenger": "Telegram",
}


@dataclass
class FolderSummary:
    path: str
    target: str
    files_deleted: int = 0
    bytes_cleaned: int = 0
    app_package: str = ""
    app_name: str = ""
    folder_label: str = ""

    @property
    def mib_cleaned(self) -> float:
        return self.bytes_cleaned / (1024 * 1024)

    @property
    def app_label(self) -> str:
        return self.app_name or self.app_package

    @property
    def display_name(self) -> str:
        if self.app_label and self.folder_label:
            return f"{self.app_label} {self.folder_label}"
        if self.app_label:
            return self.app_label
        if self.folder_label:
            return self.folder_label
        return self.path

    @property
    def detail_name(self) -> str:
        if self.app_label and self.folder_label:
            return f"{self.folder_label} ({self.app_label})"
        if self.app_label:
            return self.app_label
        if self.folder_label:
            return self.folder_label
        return self.path


@dataclass
class CleanStats:
    files_seen: int = 0
    files_deleted: int = 0
    files_skipped: int = 0
    bytes_cleaned: int = 0
    errors: list[str] = field(default_factory=list)
    folders: list[FolderSummary] = field(default_factory=list)

    def add(self, other: "CleanStats") -> None:
        self.files_seen += other.files_seen
        self.files_deleted += other.files_deleted
        self.files_skipped += other.files_skipped
        self.bytes_cleaned += other.bytes_cleaned
        self.errors.extend(other.errors)
        self.folders.extend(other.folders)

    @property
    def mib_cleaned(self) -> float:
        return self.bytes_cleaned / (1024 * 1024)


@dataclass
class CleanReport:
    started_at: str
    finished_at: str = ""
    dry_run: bool = False
    android: CleanStats = field(default_factory=CleanStats)
    termux: CleanStats = field(default_factory=CleanStats)
    chroot: CleanStats = field(default_factory=CleanStats)
    log_file: str = ""
    targets: list[str] = field(default_factory=list)

    @property
    def total(self) -> CleanStats:
        total = CleanStats()
        total.add(self.android)
        total.add(self.termux)
        total.add(self.chroot)
        return total

    @property
    def status(self) -> str:
        return "error" if self.total.errors else "ok"

    @property
    def total_mib(self) -> float:
        return self.total.mib_cleaned

    @property
    def largest_folder(self) -> FolderSummary | None:
        folders = [folder for folder in self.total.folders if folder.bytes_cleaned > 0]
        if not folders:
            return None
        return max(folders, key=lambda folder: folder.bytes_cleaned)


class Logger:
    def __init__(self, log_file: Path, verbose: bool, quiet_stdout: bool, *, persist: bool = True) -> None:
        self.log_file = log_file
        self.verbose = verbose
        self.quiet_stdout = quiet_stdout
        self.persist = persist
        if self.persist:
            self.log_file.parent.mkdir(parents=True, exist_ok=True)

    def write(self, message: str, always_print: bool = False) -> None:
        line = f"[{datetime.now().isoformat(timespec='seconds')}] {message}"
        if self.persist:
            with self.log_file.open("a", encoding="utf-8", errors="replace") as handle:
                handle.write(line + "\n")

        if not self.quiet_stdout and (self.verbose or always_print):
            print(message)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="clearCache.py",
        description="Clean Android, Termux, and Ubuntu chroot cache folders.",
    )
    parser.add_argument("--android", "-a", action="store_true", help="Clean Android app caches.")
    parser.add_argument("--termux", "-t", action="store_true", help="Clean Termux cache folders.")
    parser.add_argument("--chroot", "-c", action="store_true", help="Run BleachBit in Ubuntu chroot.")
    parser.add_argument(
        "--chroot-name",
        default=DEFAULT_CHROOT_NAME,
        help=f"chrootctl chroot name (default: {DEFAULT_CHROOT_NAME}).",
    )
    parser.add_argument("--all", "-x", action="store_true", help="Clean Android, Termux, and chroot targets.")
    parser.add_argument("--dry-run", "-d", action="store_true", help="Preview actions without deleting files.")
    parser.add_argument("--verbose", "-v", action="store_true", help="Print detailed logs.")
    parser.add_argument("--json", "-j", action="store_true", help="Output a full machine-readable JSON report.")
    parser.add_argument(
        "--autonotification-payload-only",
        "--payload-only",
        "-n",
        "-p",
        action="store_true",
        help=(
            "Use autonotification_generic_helper.py and output only the Tasker payload JSON "
            "to stdout."
        ),
    )
    parser.add_argument(
        "--helper-path",
        "-H",
        default="",
        help="Optional path to autonotification_generic_helper.py.",
    )
    parser.add_argument(
        "--max-age-days",
        "-m",
        type=float,
        default=float(os.environ.get("CACHE_CLEAN_MAX_AGE_DAYS", "0")),
        help="Only delete files older than this many days. 0 deletes all matching files.",
    )
    parser.add_argument(
        "--log-dir",
        "-l",
        default=str(LOG_DIR),
        help="Directory for timestamped cleanup logs.",
    )
    parser.add_argument(
        "--notification-id",
        "-i",
        default=DEFAULT_AN_ID,
        help="AutoNotification ID.",
    )
    parser.add_argument(
        "--notification-group",
        "-g",
        default=DEFAULT_AN_GROUP,
        help="AutoNotification group key.",
    )
    parser.add_argument(
        "--notification-category",
        "-C",
        default=DEFAULT_AN_CATEGORY,
        help="AutoNotification channel/category ID.",
    )
    parser.add_argument(
        "--open-log-command-prefix",
        "-o",
        default=DEFAULT_OPEN_LOG_COMMAND_PREFIX,
        help="AutoNotification button command prefix for opening the cleanup log.",
    )
    parser.add_argument(
        "--no-elevate",
        "-E",
        action="store_true",
        help="Do not re-execute through su before cleanup.",
    )
    return parser.parse_args(argv)

def selected_targets(args: argparse.Namespace) -> list[str]:
    if args.all:
        return ["android", "termux", "chroot"]

    targets: list[str] = []
    if args.android:
        targets.append("android")
    if args.termux:
        targets.append("termux")
    if args.chroot:
        targets.append("chroot")
    return targets


def should_skip_path(path: Path, excludes: Iterable[str]) -> bool:
    text = str(path)
    return any(exclude and exclude in text for exclude in excludes)


def is_old_enough(path: Path, max_age_days: float) -> bool:
    if max_age_days <= 0:
        return True

    try:
        age_seconds = time.time() - path.stat().st_mtime
    except OSError:
        return False

    return age_seconds >= max_age_days * 86400


def android_package_from_path(path: Path) -> str:
    parts = path.parts

    markers = (
        ("data", "user", "0"),
        ("storage", "emulated", "0", "Android", "data"),
        ("storage", "data"),
    )

    for marker in markers:
        marker_len = len(marker)
        for index in range(0, max(0, len(parts) - marker_len)):
            if tuple(parts[index:index + marker_len]) == marker:
                package_index = index + marker_len
                if package_index < len(parts):
                    candidate = parts[package_index]
                    if "." in candidate:
                        return candidate

    return ""


def android_folder_label(path: Path, package_name: str) -> str:
    if not package_name:
        return path.name

    parts = list(path.parts)
    try:
        package_index = parts.index(package_name)
    except ValueError:
        return path.name

    relative_parts = parts[package_index + 1:]
    if not relative_parts:
        return package_name

    if relative_parts[-1] == "cache":
        return "cache"

    if relative_parts[:1] == ["files"] and len(relative_parts) > 1:
        return relative_parts[-1]

    return relative_parts[-1]


def android_app_name(package_name: str) -> str:
    if not package_name:
        return ""

    if package_name in ANDROID_APP_NAME_OVERRIDES:
        return ANDROID_APP_NAME_OVERRIDES[package_name]

    apk_path = ""
    try:
        completed = subprocess.run(
            ["pm", "path", package_name],
            check=False,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        for line in (completed.stdout or "").splitlines():
            if line.startswith("package:"):
                apk_path = line.split("package:", 1)[1].strip()
                break
    except Exception:
        apk_path = ""

    aapt = shutil.which("aapt")
    if apk_path and aapt:
        try:
            completed = subprocess.run(
                [aapt, "dump", "badging", apk_path],
                check=False,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=10,
            )
            match = re.search(r"application-label:'([^']+)'", completed.stdout or "")
            if match:
                return match.group(1)
        except Exception:
            pass

    return package_name


def make_folder_summary(path: Path, target: str, stats: CleanStats) -> FolderSummary | None:
    if stats.bytes_cleaned <= 0 and stats.files_deleted <= 0:
        return None

    package_name = android_package_from_path(path) if target == "android" else ""
    return FolderSummary(
        path=str(path),
        target=target,
        files_deleted=stats.files_deleted,
        bytes_cleaned=stats.bytes_cleaned,
        app_package=package_name,
        app_name=android_app_name(package_name) if package_name else "",
        folder_label=android_folder_label(path, package_name) if target == "android" else path.name,
    )


def clean_directory(
    path: Path,
    *,
    dry_run: bool,
    max_age_days: float,
    logger: Logger,
    excludes: Iterable[str] = (),
    target: str = "",
) -> CleanStats:
    stats = CleanStats()

    if not path.is_dir():
        return stats

    logger.write(f"Scanning {path}")

    for root, dirs, files in os.walk(path, topdown=True):
        root_path = Path(root)

        dirs[:] = [
            dirname
            for dirname in dirs
            if not should_skip_path(root_path / dirname, excludes)
        ]

        for filename in files:
            file_path = root_path / filename

            if should_skip_path(file_path, excludes):
                stats.files_skipped += 1
                continue

            stats.files_seen += 1

            if not is_old_enough(file_path, max_age_days):
                stats.files_skipped += 1
                continue

            try:
                size = file_reclaimable_size(file_path)
            except FileNotFoundError:
                stats.files_skipped += 1
                logger.write(f"Skipped vanished file while scanning: {file_path}")
                continue
            except OSError as exc:
                stats.errors.append(f"stat failed: {file_path}: {exc}")
                continue

            if dry_run:
                stats.files_deleted += 1
                stats.bytes_cleaned += size
                continue

            try:
                file_path.unlink()
                stats.files_deleted += 1
                stats.bytes_cleaned += size
            except FileNotFoundError:
                stats.files_skipped += 1
                logger.write(f"Skipped vanished file while deleting: {file_path}")
            except OSError as exc:
                stats.errors.append(f"delete failed: {file_path}: {exc}")

    folder_summary = make_folder_summary(path, target, stats)
    if folder_summary is not None:
        stats.folders.append(folder_summary)
        logger.write(
            "Folder cleaned: "
            f"{folder_summary.display_name} · {format_bytes(folder_summary.bytes_cleaned)} · "
            f"{folder_summary.files_deleted} files · {folder_summary.path}"
        )

    return stats


def find_android_cache_dirs() -> list[Path]:
    cache_dirs: list[Path] = []

    for base_dir in CACHE_DIRS:
        if not base_dir.is_dir():
            continue

        for root, dirs, _files in os.walk(base_dir):
            for dirname in dirs:
                if dirname == "cache":
                    cache_dirs.append(Path(root) / dirname)

    return cache_dirs


def find_thumbnail_dirs() -> list[Path]:
    thumbnail_dirs: list[Path] = []

    if not THUMBNAIL_ROOT.is_dir():
        return thumbnail_dirs

    for root, dirs, _files in os.walk(THUMBNAIL_ROOT):
        for dirname in dirs:
            if dirname == ".thumbnails":
                thumbnail_dirs.append(Path(root) / dirname)

    return thumbnail_dirs


def telegram_dirs() -> list[Path]:
    results: list[Path] = []

    for base_dir in TELEGRAM_BASES:
        for subdir in TELEGRAM_SUBDIRS:
            path = base_dir / subdir
            if path.is_dir():
                results.append(path)

    return results


def clean_android(args: argparse.Namespace, logger: Logger) -> CleanStats:
    stats = CleanStats()
    logger.write("Cleaning Android cache folders", always_print=True)

    targets = [
        *find_android_cache_dirs(),
        *find_thumbnail_dirs(),
        *telegram_dirs(),
        *[path for path in ADDITIONAL_ANDROID_PATHS if path.is_dir()],
    ]

    for path in targets:
        stats.add(
            clean_directory(
                path,
                dry_run=args.dry_run,
                max_age_days=args.max_age_days,
                logger=logger,
                target="android",
            )
        )

    return stats


def clean_termux(args: argparse.Namespace, logger: Logger) -> CleanStats:
    stats = CleanStats()
    logger.write("Cleaning Termux folders", always_print=True)

    for path in TERMUX_CACHE_DIRS:
        if not str(path):
            continue

        if path.is_dir():
            stats.add(
                clean_directory(
                    path,
                    dry_run=args.dry_run,
                    max_age_days=args.max_age_days,
                    logger=logger,
                    excludes=TERMUX_EXCLUDES,
                    target="termux",
                )
            )

    return stats


def parse_size_to_bytes(value: str, unit: str) -> int:
    number = float(value.replace(",", ""))
    normalized_unit = unit.strip().lower().replace("bytes", "b").replace("byte", "b")

    multipliers = {
        "b": 1,
        "kb": 1024,
        "kib": 1024,
        "mb": 1024**2,
        "mib": 1024**2,
        "gb": 1024**3,
        "gib": 1024**3,
        "tb": 1024**4,
        "tib": 1024**4,
    }
    return int(number * multipliers.get(normalized_unit, 1))


def parse_bleachbit_recovered_bytes(output: str) -> int:
    patterns = (
        r"Disk space recovered:\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*([KMGT]i?B|[KMGT]?B|bytes?)",
        r"Recovered disk space:\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*([KMGT]i?B|[KMGT]?B|bytes?)",
        r"disk space to be recovered:\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*([KMGT]i?B|[KMGT]?B|bytes?)",
    )

    for pattern in patterns:
        match = re.search(pattern, output, re.IGNORECASE)
        if match:
            return parse_size_to_bytes(match.group(1), match.group(2))

    return 0


def format_bytes(byte_count: int, *, binary: bool = True) -> str:
    base = 1024 if binary else 1000
    units = ("B", "KiB", "MiB", "GiB", "TiB") if binary else ("B", "KB", "MB", "GB", "TB")
    value = float(max(0, byte_count))

    for unit in units:
        if value < base or unit == units[-1]:
            if unit == "B":
                return f"{int(value)} {unit}"
            if value < 10:
                return f"{value:.2f} {unit}"
            if value < 100:
                return f"{value:.1f} {unit}"
            return f"{value:.0f} {unit}"
        value /= base

    return f"{byte_count} B"


def file_reclaimable_size(path: Path) -> int:
    stat_result = path.stat()
    allocated_blocks = getattr(stat_result, "st_blocks", 0)

    if allocated_blocks > 0:
        return int(allocated_blocks * 512)

    return int(stat_result.st_size)


BLEACHBIT_PRESET_BOOTSTRAP = r"""
from __future__ import annotations

import configparser
import os
import pwd
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path


def fail(message: str) -> None:
    raise SystemExit(f"BLEACHBIT_PRESET_ERROR {message}")


bleachbit = shutil.which("bleachbit")
if not bleachbit:
    fail("bleachbit is not installed or is not in PATH")

entry = pwd.getpwuid(os.geteuid())
target_home = Path(entry.pw_dir or os.environ.get("HOME") or ("/root" if os.geteuid() == 0 else "."))
mode = "root" if os.geteuid() == 0 else "user"
config_dir = target_home / ".config" / "bleachbit"
config_file = config_dir / "bleachbit.ini"
selected_file = config_dir / "thorough-preset-selected.txt"

config = configparser.RawConfigParser(interpolation=None, delimiters=("=",), strict=False)
config.optionxform = str
if config_file.is_file():
    try:
        with config_file.open("r", encoding="utf-8-sig", errors="surrogateescape") as handle:
            config.read_file(handle)
    except (OSError, configparser.Error):
        config = configparser.RawConfigParser(interpolation=None, delimiters=("=",), strict=False)
        config.optionxform = str

truthy = {"1", "true", "yes", "on"}
existing_selected = []
if config.has_section("tree"):
    existing_selected = sorted(
        option
        for option, value in config.items("tree")
        if value.strip().lower() in truthy
    )

if existing_selected:
    print(
        f"BLEACHBIT_PRESET_STATUS existing mode={mode} "
        f"home={target_home} selected={len(existing_selected)}"
    )
    raise SystemExit(0)

completed = subprocess.run(
    [bleachbit, "--list-cleaners"],
    check=False,
    text=True,
    stdout=subprocess.PIPE,
    stderr=subprocess.STDOUT,
    env={**os.environ, "HOME": str(target_home), "XDG_CONFIG_HOME": str(target_home / ".config")},
)
if completed.returncode != 0:
    fail(f"bleachbit --list-cleaners failed rc={completed.returncode}: {(completed.stdout or '').strip()}")

record = re.compile(r"^[A-Za-z0-9_+-]+\.[A-Za-z0-9_+-]+$")
available = sorted({line.strip() for line in (completed.stdout or "").splitlines() if record.fullmatch(line.strip())})
if not available:
    fail("bleachbit returned no cleaner options")

blocked_fragments = (
    "password",
    "cookie",
    "session",
    "bookmark",
    "autofill",
    "form_history",
    "site_preferences",
    "permission",
    "open_tabs",
    "saved_",
    "account",
    "wallet",
    "sync",
    "localization",
    "empty_space",
    "free_disk_space",
    "custom",
    "autoremove",
)

user_exact = {
    "system.cache",
    "system.tmp",
    "system.trash",
    "system.recent_documents",
    "thumbnails.cache",
    "x11.debug_logs",
}

root_exact = {
    "apt.clean",
    "apt.autoclean",
    "apt.package_lists",
    "journald.clean",
    "snap.disabled",
    "system.cache",
    "system.tmp",
    "system.trash",
    "system.logs",
    "system.rotated_logs",
}

browser_cleaners = {
    "brave",
    "chromium",
    "epiphany",
    "firefox",
    "google_chrome",
    "librewolf",
    "microsoft_edge",
    "opera",
    "palemoon",
    "seamonkey",
    "vivaldi",
    "waterfox",
}

application_cleaners = {
    "audacious",
    "discord",
    "evolution",
    "exaile",
    "filezilla",
    "geary",
    "gedit",
    "gimp",
    "gnome",
    "google_earth",
    "hexchat",
    "java",
    "kde",
    "libreoffice",
    "liferea",
    "nautilus",
    "openoffice",
    "pidgin",
    "python",
    "recoll",
    "rhythmbox",
    "slack",
    "teamviewer",
    "thunderbird",
    "transmission",
    "vlc",
    "vscode",
    "wine",
    "winetricks",
    "x11",
}

browser_tokens = ("cache", "history", "vacuum", "crash", "thumbnail", "temporary", "tmp", "log")
application_tokens = ("cache", "log", "crash", "thumbnail", "temporary", "tmp", "recent", "vacuum")

selected = []
for cleaner_option in available:
    cleaner, option = cleaner_option.split(".", 1)
    lowered = cleaner_option.lower()
    if any(fragment in lowered for fragment in blocked_fragments):
        continue
    if mode == "root":
        if cleaner_option in root_exact:
            selected.append(cleaner_option)
        continue
    if cleaner_option in user_exact:
        selected.append(cleaner_option)
    elif cleaner in browser_cleaners and any(token in option for token in browser_tokens):
        selected.append(cleaner_option)
    elif cleaner in application_cleaners and any(token in option for token in application_tokens):
        selected.append(cleaner_option)

selected = sorted(set(selected))
if not selected:
    fail(f"no compatible {mode} cleaner options matched this BleachBit installation")

config_dir.mkdir(parents=True, exist_ok=True)
if config_file.exists():
    backup = config_file.with_name(f"{config_file.name}.backup.{datetime.now():%Y%m%d-%H%M%S}")
    shutil.copy2(config_file, backup)

if not config.has_section("bleachbit"):
    config.add_section("bleachbit")
config.set("bleachbit", "delete_confirmation", "True")
config.set("bleachbit", "expert_mode", "False")
config.set("bleachbit", "shred", "False")

if config.has_section("tree"):
    config.remove_section("tree")
config.add_section("tree")
for cleaner_option in selected:
    config.set("tree", cleaner_option, "True")

temporary_config = config_file.with_suffix(".ini.tmp")
with temporary_config.open("w", encoding="utf-8-sig", newline="\n") as handle:
    config.write(handle, space_around_delimiters=False)
os.replace(temporary_config, config_file)
os.chmod(config_file, 0o600)

selected_file.write_text(
    "# BleachBit thorough preset\n"
    f"# mode={mode}\n"
    f"# selected={len(selected)}\n"
    + "\n".join(selected)
    + "\n",
    encoding="utf-8",
)
os.chmod(selected_file, 0o600)
print(f"BLEACHBIT_PRESET_STATUS created mode={mode} home={target_home} selected={len(selected)}")
"""


def chroot_exec(args: argparse.Namespace, command: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "sudo",
            CHROOTCTL_BIN,
            "--name",
            args.chroot_name,
            "exec",
            "--",
            "zsh",
            "-ilc",
            command,
        ],
        check=False,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )


def embedded_python_command(source: str) -> str:
    encoded = base64.b64encode(source.encode("utf-8")).decode("ascii")
    loader = (
        "import base64; "
        f"exec(compile(base64.b64decode({encoded!r}), '<embedded-bleachbit-preset>', 'exec'))"
    )
    return f"python3 -c {shlex.quote(loader)}"


def chroot_regular_user_finder_command() -> str:
    source = (
        "import pwd; "
        "print(next((entry.pw_name for entry in pwd.getpwall() "
        "if entry.pw_uid >= 1000 and entry.pw_name != 'nobody' "
        "and entry.pw_shell not in ('/usr/sbin/nologin', '/sbin/nologin', '/bin/false')), ''))"
    )
    return f"python3 -c {shlex.quote(source)}"


def build_chroot_bleachbit_command(*, root: bool, dry_run: bool) -> str:
    bootstrap = embedded_python_command(BLEACHBIT_PRESET_BOOTSTRAP)
    bleachbit_action = "--preview" if dry_run else "--clean"
    bleachbit = f"bleachbit {bleachbit_action} --preset"

    if root:
        return f"sudo -H {bootstrap} && sudo -H {bleachbit}"

    # chrootctl normally enters as the configured user. If it enters as root,
    # choose the first interactive UID >= 1000 account and run both steps as it.
    finder = chroot_regular_user_finder_command()
    return (
        'if [ "$(id -u)" -eq 0 ]; then '
        f'u="$({finder})"; '
        '[ -n "$u" ] || { echo "No regular chroot user found" >&2; exit 67; }; '
        f'sudo -H -u "$u" {bootstrap} && sudo -H -u "$u" {bleachbit}; '
        'else '
        f'{bootstrap} && {bleachbit}; '
        'fi'
    )


def clean_chroot(args: argparse.Namespace, logger: Logger) -> CleanStats:
    stats = CleanStats()
    logger.write(f"Running BleachBit in Ubuntu chroot '{args.chroot_name}'", always_print=True)

    commands = (
        ("user", build_chroot_bleachbit_command(root=False, dry_run=args.dry_run)),
        ("root", build_chroot_bleachbit_command(root=True, dry_run=args.dry_run)),
    )

    for label, command in commands:
        try:
            completed = chroot_exec(args, command)
            output = completed.stdout or ""
            if output.strip():
                logger.write(f"BleachBit output ({label}):\n{output.rstrip()}")

            if completed.returncode != 0:
                compact_output = " ".join(output.split())
                stats.errors.append(
                    f"BleachBit failed ({label}) rc={completed.returncode}: {compact_output[:1200]}"
                )
                logger.write(f"BleachBit failed ({label}) rc={completed.returncode}", always_print=True)
                continue

            recovered_bytes = parse_bleachbit_recovered_bytes(output)
            stats.files_seen += 1
            stats.files_deleted += 1
            stats.bytes_cleaned += recovered_bytes

            preset_status = "created" if "BLEACHBIT_PRESET_STATUS created" in output else "existing"
            if args.dry_run:
                logger.write(
                    f"[DRY RUN] BleachBit preview completed ({label}; preset {preset_status})",
                    always_print=True,
                )
            elif recovered_bytes > 0:
                logger.write(
                    f"BleachBit cleaned {format_bytes(recovered_bytes)} ({label}; preset {preset_status})",
                    always_print=True,
                )
            else:
                logger.write(
                    f"BleachBit run completed ({label}; preset {preset_status}); no recovered size found",
                    always_print=True,
                )
        except Exception as exc:
            stats.errors.append(f"BleachBit execution failed ({label}): {exc}")
            logger.write(f"BleachBit execution failed ({label}): {exc}", always_print=True)

    return stats


def touch_marker(logger: Logger) -> None:
    try:
        LAST_RUN_MARKER.parent.mkdir(parents=True, exist_ok=True)
        LAST_RUN_MARKER.touch()
    except OSError as exc:
        logger.write(f"Could not touch marker {LAST_RUN_MARKER}: {exc}")


def html_escape(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def format_top_folder(folder: FolderSummary | None, *, html: bool = False) -> str:
    if folder is None:
        return "None"

    size_text = format_bytes(folder.bytes_cleaned)
    text = f"{folder.display_name}: {size_text}"
    return html_escape(text) if html else text


def build_toast_html_text(report: CleanReport) -> str:
    total = report.total
    mode = "Preview" if report.dry_run else "Cleaned"
    status_icon = "⚠️" if report.status == "error" else "🧹"
    status_text = "Cache clean issues" if report.status == "error" else "Cache clean complete"
    top_folder = report.largest_folder

    lines = [
        f"<b>{html_escape(status_icon + ' ' + status_text)}</b>",
        f"{html_escape(mode)}: <b>{format_bytes(total.bytes_cleaned)}</b> · {total.files_deleted} files",
        (
            f"Android: {format_bytes(report.android.bytes_cleaned)} · "
            f"Termux: {format_bytes(report.termux.bytes_cleaned)} · "
            f"Chroot: {format_bytes(report.chroot.bytes_cleaned)}"
        ),
    ]

    if top_folder is not None:
        lines.append(f"Top: <b>{format_top_folder(top_folder, html=True)}</b>")

    if total.errors:
        lines.append(f"Errors: <b>{len(total.errors)}</b>")
        lines.extend(f"• {html_escape(error)}" for error in total.errors[:3])

        if len(total.errors) > 3:
            lines.append(f"… {len(total.errors) - 3} more errors")

    return "<br>".join(lines)


def build_notification_text(report: CleanReport) -> tuple[str, str, str]:
    total = report.total
    mode = "Preview" if report.dry_run else "Cleaned"
    title = "🧹 Cache clean complete" if report.status == "ok" else "⚠️ Cache clean issues"
    top_folder = report.largest_folder

    if report.status == "ok":
        text = f"{mode}: {format_bytes(total.bytes_cleaned)} · {total.files_deleted} files"
    else:
        text = f"{mode}: {format_bytes(total.bytes_cleaned)} · {len(total.errors)} errors"

    if top_folder is not None:
        top_label = top_folder.display_name
        if top_label:
            text = f"{text} · Top: {top_label}"

    details = [
        f"<b>{html_escape(title)}</b><br>",
        f"{html_escape(text)}<br><br>",
        f"<b>Total:</b> {format_bytes(total.bytes_cleaned)} · {total.files_deleted} files<br>",
        f"<b>Top cleaned folder:</b> {format_top_folder(top_folder, html=True)}<br>",
        f"<b>Android:</b> {format_bytes(report.android.bytes_cleaned)} · {report.android.files_deleted} files<br>",
        f"<b>Termux:</b> {format_bytes(report.termux.bytes_cleaned)} · {report.termux.files_deleted} files<br>",
        f"<b>Chroot:</b> {format_bytes(report.chroot.bytes_cleaned)} · {report.chroot.files_deleted} runs<br>",
        f"<b>Mode:</b> {'dry run' if report.dry_run else 'cleanup'}<br>",
        f"<b>Log:</b> {html_escape(report.log_file)}",
    ]

    if top_folder is not None and top_folder.app_package:
        details.extend([
            "<br>",
            f"<b>Top app:</b> {html_escape(top_folder.app_label)}<br>",
            f"<b>Package:</b> {html_escape(top_folder.app_package)}<br>",
            f"<b>Folder:</b> {html_escape(top_folder.folder_label or top_folder.path)}<br>",
            f"<b>Path:</b> {html_escape(top_folder.path)}",
        ])

    if total.errors:
        details.extend(["<br><br><b>Errors:</b><br>"])
        for error in total.errors[:10]:
            details.append(f"• {html_escape(error)}<br>")
        if len(total.errors) > 10:
            details.append(f"… {len(total.errors) - 10} more errors. See log.")

    return title, text, "".join(details)

def build_tasker_fields(report: CleanReport, args: argparse.Namespace) -> dict[str, str]:
    title, text, text_expanded = build_notification_text(report)
    color = "#4CAF50" if report.status == "ok" and not report.dry_run else "#FF9800"
    if report.status == "error":
        color = "#F44336"

    return {
        "an_debug_flash": "false",
        "an_notification_id": args.notification_id,
        "an_notification_title": title,
        "an_notification_title_expanded": title,
        "an_notification_text": text,
        "an_notification_text_expanded": text_expanded,
        "an_notification_subtext": "Dry run" if report.dry_run else "Cache cleanup",
        "an_notification_ticker": text,
        "an_notification_icon": DEFAULT_AN_ICON,
        "an_notification_icon_when_expanded": DEFAULT_AN_ICON,
        "an_status_bar_icon_name": DEFAULT_AN_ICON,
        "an_status_bar_text_size": "16",
        "an_notification_background_color": color,
        "an_notification_group_key": args.notification_group,
        "an_notification_category_id": args.notification_category,
        "an_notification_priority": "1",
        "an_notification_persistent": "false",
        "an_notification_timeout": "2147483647",
        "an_notification_number": str(report.total.files_deleted),
        "an_notification_content_info": format_bytes(report.total.bytes_cleaned),
        "an_notification_extra_info": format_top_folder(report.largest_folder),
        "toast_html_text": build_toast_html_text(report),
        "an_dismiss_on_touch": "false",
        "an_button_1_command": f"{args.open_log_command_prefix}=:={report.log_file}",
        "an_button_1_label": "Open Log",
        "an_button_1_icon_name": DEFAULT_AN_ICON,
    }


def helper_search_paths(args: argparse.Namespace) -> list[Path]:
    candidates: list[Path] = []

    if args.helper_path:
        candidates.append(Path(args.helper_path).expanduser())

    env_homes = [
        os.environ.get("TERMUX__HOME"),
        os.environ.get("HOME"),
        str(TERMUX_HOME),
    ]

    for home in env_homes:
        if home:
            candidates.append(Path(home).expanduser() / ".termux/tasker/autonotification_generic_helper.py")

    script_dir = Path(__file__).resolve().parent
    candidates.extend(
        [
            script_dir / "autonotification_generic_helper.py",
            Path.home() / ".termux/tasker/autonotification_generic_helper.py",
            Path.home() / ".local/share/dotcli/dotfiles/termux/tasker/autonotification_generic_helper.py",
        ]
    )

    unique: list[Path] = []
    seen: set[str] = set()

    for candidate in candidates:
        key = str(candidate)
        if key not in seen:
            seen.add(key)
            unique.append(candidate)

    return unique


def load_generic_helper(args: argparse.Namespace) -> Any | None:
    for candidate in helper_search_paths(args):
        if not candidate.is_file():
            continue

        try:
            spec = importlib.util.spec_from_file_location("autonotification_generic_helper", candidate)
            if spec is None or spec.loader is None:
                continue

            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)
            return module
        except Exception:
            continue

    return None


def build_helper_fields(report: CleanReport, args: argparse.Namespace, helper: Any) -> dict[str, str]:
    title, text, text_expanded = build_notification_text(report)
    color = "#4CAF50" if report.status == "ok" and not report.dry_run else "#FF9800"
    if report.status == "error":
        color = "#F44336"

    builder = getattr(helper, "build_autonotification_fields", None)
    if not callable(builder):
        return {}

    button_class = getattr(helper, "AutoNotificationButton", None)
    buttons = None
    if callable(button_class):
        buttons = [
            button_class(
                action=f"{args.open_log_command_prefix}=:={report.log_file}",
                label="Open Log",
                icon=DEFAULT_AN_ICON,
            )
        ]

    return builder(
        notification_id=args.notification_id,
        title=title,
        title_expanded=title,
        text=text,
        text_expanded=text_expanded,
        subtext="Dry run" if report.dry_run else "Cache cleanup",
        ticker=text,
        icon=DEFAULT_AN_ICON,
        status_bar_icon_manual=DEFAULT_AN_ICON,
        background_color=color,
        grouping=args.notification_group,
        category_id=args.notification_category,
        priority="1",
        persistent=False,
        update=False,
        timeout="2147483647",
        number=str(report.total.files_deleted),
        content_info=format_bytes(report.total.bytes_cleaned),
        extra_info=format_top_folder(report.largest_folder),
        dismiss_on_touch=False,
        share=False,
        buttons=buttons,
        use_html=True,
    )


def helper_tasker_fields(helper: Any, fields: dict[str, str]) -> dict[str, str]:
    prefix_tasker_fields = getattr(helper, "prefix_tasker_fields", None)
    name_map = getattr(helper, "DEFAULT_DESCRIPTIVE_TASKER_NAME_MAP", None)

    if callable(prefix_tasker_fields):
        return prefix_tasker_fields(
            fields,
            prefix="an_",
            compact=True,
            tasker_name_map=name_map if isinstance(name_map, dict) else None,
        )

    return {f"an_{name}": value for name, value in fields.items() if value != ""}

def build_autonotification_payload(
    fields: dict[str, str],
    args: argparse.Namespace,
    report: CleanReport | None = None,
    *,
    require_helper: bool = False,
) -> dict[str, Any]:
    helper = load_generic_helper(args)

    if helper is not None and report is not None:
        helper_fields = build_helper_fields(report, args, helper)

        if helper_fields:
            tasker_fields = helper_tasker_fields(helper, helper_fields)
            tasker_fields["toast_html_text"] = build_toast_html_text(report)
            return {
                "tasker_fields": tasker_fields,
            }

    if require_helper:
        fields = dict(fields)
        fields["an_notification_title"] = "Cache clean helper missing"
        fields["an_notification_text"] = "autonotification_generic_helper.py was not found"
        fields["an_notification_text_expanded"] = (
            "Expected helper at $TERMUX__HOME/.termux/tasker/ or "
            "$HOME/.termux/tasker/."
        )

    return {
        "tasker_fields": fields,
    }

def report_to_dict(report: CleanReport) -> dict[str, Any]:
    payload = asdict(report)
    payload["total"] = asdict(report.total)
    payload["total_mib"] = report.total_mib
    payload["total_formatted"] = format_bytes(report.total.bytes_cleaned)
    payload["toast_html_text"] = build_toast_html_text(report)
    payload["status"] = report.status
    payload["largest_folder"] = asdict(report.largest_folder) if report.largest_folder else None
    return payload


def print_human_summary(report: CleanReport, logger: Logger) -> None:
    logger.write(f"Android folders cleaned: {format_bytes(report.android.bytes_cleaned)}", always_print=True)
    logger.write(f"Termux folders cleaned: {format_bytes(report.termux.bytes_cleaned)}", always_print=True)
    logger.write(f"BleachBit cleaned: {format_bytes(report.chroot.bytes_cleaned)}", always_print=True)
    logger.write(f"Total cleaned: {format_bytes(report.total.bytes_cleaned)}", always_print=True)
    logger.write(f"Cleanup complete (dry-run: {report.dry_run})", always_print=True)
    logger.write(f"Top cleaned folder: {format_top_folder(report.largest_folder)}", always_print=True)
    logger.write(f"Log file: {report.log_file}", always_print=True)

    if report.total.errors:
        logger.write(f"Errors: {len(report.total.errors)}", always_print=True)


def running_as_root() -> bool:
    geteuid = getattr(os, "geteuid", None)
    if not callable(geteuid):
        return False
    return geteuid() == 0


def elevate_before_operations(args: argparse.Namespace, argv: list[str]) -> None:
    if args.no_elevate or running_as_root():
        return

    if os.environ.get("CACHE_CLEAN_ELEVATED") == "1":
        return

    script_path = str(Path(__file__).resolve())
    command = " ".join(shlex.quote(part) for part in [sys.executable, script_path, *argv])
    env_command = f"CACHE_CLEAN_ELEVATED=1 {command}"

    try:
        os.execvp("su", ["su", "-c", env_command])
    except OSError as exc:
        raise SystemExit(f"Failed to elevate with su before cleanup: {exc}") from exc


def main(argv: list[str] | None = None) -> int:
    raw_argv = sys.argv[1:] if argv is None else argv
    args = parse_args(raw_argv)

    elevate_before_operations(args, raw_argv)

    targets = selected_targets(args)

    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    log_file = Path(args.log_dir).expanduser() / f"{LOG_BASENAME}.{timestamp}"
    quiet_stdout = args.autonotification_payload_only or args.json
    logger = Logger(log_file, args.verbose, quiet_stdout=quiet_stdout, persist=not args.dry_run)

    report = CleanReport(
        started_at=datetime.now().isoformat(timespec="seconds"),
        dry_run=args.dry_run,
        log_file=str(log_file),
        targets=targets,
    )

    if not targets:
        report.finished_at = datetime.now().isoformat(timespec="seconds")
        report.total.errors.append("No cleanup target selected. Use --android, --termux, --chroot, or --all.")
        output_report(report, args)
        return 2

    if not args.dry_run:
        touch_marker(logger)

    if "android" in targets:
        report.android = clean_android(args, logger)

    if "termux" in targets:
        report.termux = clean_termux(args, logger)

    if "chroot" in targets:
        report.chroot = clean_chroot(args, logger)

    report.finished_at = datetime.now().isoformat(timespec="seconds")
    output_report(report, args)

    return 1 if report.total.errors else 0

def output_report(report: CleanReport, args: argparse.Namespace) -> None:
    if args.autonotification_payload_only:
        fields = build_tasker_fields(report, args)
        payload = build_autonotification_payload(fields, args, report, require_helper=True)
        sys.stdout.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
        return

    if args.json:
        payload = report_to_dict(report)
        payload["autonotification"] = build_autonotification_payload(build_tasker_fields(report, args), args, report)
        sys.stdout.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
        return

    logger = Logger(Path(report.log_file), args.verbose, quiet_stdout=False)
    print_human_summary(report, logger)


if __name__ == "__main__":
    raise SystemExit(main())
