#!/usr/bin/env python3

from __future__ import annotations

import atexit
import hashlib
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Optional

SCRIPT_NAME = Path(sys.argv[0]).name
RCLONE_BIN = os.environ.get("RCLONE_BIN", "rclone")
LOCAL_DIR = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("LOCAL_DIR", "")
REMOTE_PATH = sys.argv[2] if len(sys.argv) > 2 else os.environ.get("REMOTE_PATH", "")
LOG_FILE = sys.argv[3] if len(sys.argv) > 3 else os.environ.get("LOG_FILE", "")
BASE_DIR = os.environ.get("BASE_DIR", "/sdcard/Tasker/rclone-check")
LOCK_MAX_AGE_SEC_RAW = os.environ.get("LOCK_MAX_AGE_SEC", "21600")
LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")
MAX_PATHS_RAW = os.environ.get("MAX_PATHS", "100")
RCLONE_FAST_LIST = os.environ.get("RCLONE_FAST_LIST", "0")
RCLONE_EXCLUDES = os.environ.get("RCLONE_EXCLUDES", "")
AN_ID = os.environ.get("AN_ID", "rclone_sync_check")
AN_STATUS_BAR_ICON = os.environ.get("AN_STATUS_BAR_ICON", "ic_action_done")
AN_GROUPING = os.environ.get("AN_GROUPING", "rclone_sync_check")
AN_CATEGORY_ID = os.environ.get("AN_CATEGORY_ID", "rclone_sync_check")
STAMP = time.strftime("%Y%m%d-%H%M%S")

BASE_DIR_PATH = Path(BASE_DIR)
LOCKS_DIR = BASE_DIR_PATH / "locks"


def build_lock_key(local_dir: str, remote_path: str) -> str:
    raw = f"{Path(local_dir).resolve()}::{remote_path}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


LOCK_KEY = build_lock_key(LOCAL_DIR or ".", REMOTE_PATH or "")
LOCK_DIR = LOCKS_DIR / f"{LOCK_KEY}.lock"
PID_FILE = LOCK_DIR / "pid"
LOCK_INFO_FILE = LOCK_DIR / "job.json"

COMBINED_FILE = BASE_DIR_PATH / f"combined-{STAMP}.txt"
SYNC_STDOUT_FILE = BASE_DIR_PATH / f"sync-stdout-{STAMP}.txt"
SYNC_STDERR_FILE = BASE_DIR_PATH / f"sync-stderr-{STAMP}.txt"
CHECK_STDOUT_FILE = BASE_DIR_PATH / f"check-stdout-{STAMP}.txt"
CHECK_STDERR_FILE = BASE_DIR_PATH / f"check-stderr-{STAMP}.txt"

_owns_lock = False


def resolve_helper_path(filename: str) -> Path:
    script_dir = Path(__file__).resolve().parent
    candidates = [
        script_dir / filename,
        Path.home() / ".termux" / "tasker" / filename,
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(f"{filename} not found in script directory or ~/.termux/tasker")


def load_helper_module(filename: str, module_name: str) -> Any:
    helper_path = resolve_helper_path(filename)
    spec = importlib.util.spec_from_file_location(module_name, helper_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {module_name} from {helper_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


try:
    helper = load_helper_module("rclone_sync_autonotification_helper.py", "autonotification_helper")
except Exception as exc:
    sys.stdout.write(
        json.dumps(
            {
                "status": "error",
                "script_rc": 2,
                "sync_rc": -1,
                "check_rc": -1,
                "rclone_rc": -1,
                "message": f"failed to load autonotification helper: {exc}",
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        + "\n"
    )
    raise SystemExit(2)


def parse_non_negative_int(name: str, raw: str) -> int:
    if not raw.isdigit():
        fail_json(f"{name} must be a non-negative integer", 2, -1, -1)
    return int(raw)


def is_trueish(raw: str) -> bool:
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def parse_excludes(raw: str) -> list[str]:
    if not raw.strip():
        return []
    return [item.strip() for item in raw.splitlines() if item.strip()]


LOCK_MAX_AGE_SEC = parse_non_negative_int("LOCK_MAX_AGE_SEC", LOCK_MAX_AGE_SEC_RAW)
MAX_PATHS = parse_non_negative_int("MAX_PATHS", MAX_PATHS_RAW)
USE_FAST_LIST = is_trueish(RCLONE_FAST_LIST)
EXCLUDES = parse_excludes(RCLONE_EXCLUDES)


def file_mtime_epoch(path: Path) -> int:
    try:
        return int(path.stat().st_mtime)
    except OSError:
        return 0


def lock_age_sec() -> int:
    if not PID_FILE.exists():
        return 0
    mtime = file_mtime_epoch(PID_FILE)
    now = int(time.time())
    if mtime <= 0 or now <= mtime:
        return 0
    return now - mtime


def limited_paths_for_prefix(prefix: str, file_path: Path, limit: int) -> list[str]:
    results: list[str] = []
    if not file_path.exists():
        return results

    target = f"{prefix} "
    with file_path.open("r", encoding="utf-8", errors="replace") as fh:
        for raw_line in fh:
            line = raw_line.rstrip("\r\n")
            if line.startswith(target):
                if len(results) >= limit:
                    continue
                results.append(line[len(target):])
    return results


def count_combined_prefix(prefix: str, file_path: Path) -> int:
    count = 0
    if not file_path.exists():
        return count

    target = f"{prefix} "
    with file_path.open("r", encoding="utf-8", errors="replace") as fh:
        for raw_line in fh:
            if raw_line.startswith(target):
                count += 1
    return count


def remove_lock_files() -> None:
    try:
        PID_FILE.unlink(missing_ok=True)
    except TypeError:
        if PID_FILE.exists():
            PID_FILE.unlink()
    except OSError:
        pass

    try:
        LOCK_INFO_FILE.unlink(missing_ok=True)
    except TypeError:
        if LOCK_INFO_FILE.exists():
            LOCK_INFO_FILE.unlink()
    except OSError:
        pass

    try:
        LOCK_DIR.rmdir()
    except OSError:
        pass


def cleanup_lock() -> None:
    global _owns_lock
    if not _owns_lock:
        return

    try:
        if PID_FILE.exists():
            current_pid = PID_FILE.read_text(encoding="utf-8", errors="replace").strip()
            if current_pid == str(os.getpid()):
                remove_lock_files()
    finally:
        _owns_lock = False


def signal_cleanup(signum: int, _frame: Any) -> None:
    cleanup_lock()
    raise SystemExit(128 + signum)


atexit.register(cleanup_lock)
for _sig in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
    try:
        signal.signal(_sig, signal_cleanup)
    except (ValueError, OSError, AttributeError):
        pass


def build_rclone_common_args() -> list[str]:
    args: list[str] = []
    if USE_FAST_LIST:
        args.append("--fast-list")
    for pattern in EXCLUDES:
        args.extend(["--exclude", pattern])
    args.extend(["--log-file", LOG_FILE, "--log-level", LOG_LEVEL])
    return args


def write_lock_metadata() -> None:
    payload = {
        "pid": os.getpid(),
        "lock_key": LOCK_KEY,
        "local_dir": LOCAL_DIR,
        "remote_path": REMOTE_PATH,
        "created_at_epoch": int(time.time()),
    }
    LOCK_INFO_FILE.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )


def print_json(
    status: str,
    script_rc: int,
    sync_rc: int,
    check_rc: int,
    message: str,
    match_count: int = 0,
    missing_on_dst_count: int = 0,
    missing_on_src_count: int = 0,
    differ_count: int = 0,
    error_count: int = 0,
    active_pid: Optional[int] = None,
    current_lock_age_sec: int = 0,
) -> None:
    missing_on_dst_paths = limited_paths_for_prefix("+", COMBINED_FILE, MAX_PATHS)
    missing_on_src_paths = limited_paths_for_prefix("-", COMBINED_FILE, MAX_PATHS)
    differ_paths = limited_paths_for_prefix("*", COMBINED_FILE, MAX_PATHS)
    error_paths = limited_paths_for_prefix("!", COMBINED_FILE, MAX_PATHS)

    toast_text = helper.build_toast_text(
        status,
        match_count,
        missing_on_dst_count,
        missing_on_src_count,
        differ_count,
        error_count,
    )
    toast_html = helper.build_toast_html(
        status,
        match_count,
        missing_on_dst_count,
        missing_on_src_count,
        differ_count,
        error_count,
    )

    payload = {
        "status": status,
        "script_rc": script_rc,
        "sync_rc": sync_rc,
        "check_rc": check_rc,
        "rclone_rc": check_rc if check_rc != -1 else sync_rc,
        "message": message,
        "toast_text": toast_text,
        "toast_html": toast_html,
        "local_dir": LOCAL_DIR,
        "remote_path": REMOTE_PATH,
        "log_file": LOG_FILE,
        "log_level": LOG_LEVEL,
        "fast_list": USE_FAST_LIST,
        "excludes": EXCLUDES,
        "base_dir": str(BASE_DIR_PATH),
        "locks_dir": str(LOCKS_DIR),
        "lock_key": LOCK_KEY,
        "lock_dir": str(LOCK_DIR),
        "pid_file": str(PID_FILE),
        "lock_info_file": str(LOCK_INFO_FILE),
        "lock_max_age_sec": LOCK_MAX_AGE_SEC,
        "lock_age_sec": current_lock_age_sec,
        "max_paths": MAX_PATHS,
        "active_pid": active_pid,
        "combined_file": str(COMBINED_FILE),
        "sync_stdout_file": str(SYNC_STDOUT_FILE),
        "sync_stderr_file": str(SYNC_STDERR_FILE),
        "check_stdout_file": str(CHECK_STDOUT_FILE),
        "check_stderr_file": str(CHECK_STDERR_FILE),
        "counts": {
            "match": match_count,
            "missing_on_dst": missing_on_dst_count,
            "missing_on_src": missing_on_src_count,
            "differ": differ_count,
            "error": error_count,
        },
        "paths": {
            "missing_on_dst": missing_on_dst_paths,
            "missing_on_src": missing_on_src_paths,
            "differ": differ_paths,
            "error": error_paths,
        },
        "paths_truncated": {
            "missing_on_dst": missing_on_dst_count > MAX_PATHS,
            "missing_on_src": missing_on_src_count > MAX_PATHS,
            "differ": differ_count > MAX_PATHS,
            "error": error_count > MAX_PATHS,
        },
        "autonotification": helper.build_autonotification_envelope(
            status=status,
            message=message,
            local_dir=LOCAL_DIR,
            remote_path=REMOTE_PATH,
            match_count=match_count,
            missing_on_dst_count=missing_on_dst_count,
            missing_on_src_count=missing_on_src_count,
            differ_count=differ_count,
            error_count=error_count,
            missing_on_dst_paths=missing_on_dst_paths,
            missing_on_src_paths=missing_on_src_paths,
            differ_paths=differ_paths,
            error_paths=error_paths,
            max_paths=MAX_PATHS,
            an_id=AN_ID,
            an_status_bar_icon=AN_STATUS_BAR_ICON,
            an_grouping=AN_GROUPING,
            an_category_id=AN_CATEGORY_ID,
        ),
    }

    sys.stdout.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def fail_json(
    message: str,
    script_rc: int = 2,
    sync_rc: int = -1,
    check_rc: int = -1,
    active_pid: Optional[int] = None,
    current_lock_age_sec: int = 0,
) -> None:
    print_json(
        "error",
        script_rc,
        sync_rc,
        check_rc,
        message,
        0,
        0,
        0,
        0,
        0,
        active_pid,
        current_lock_age_sec,
    )
    raise SystemExit(script_rc)


def ensure_parent_dir(target: str) -> None:
    try:
        Path(target).parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        fail_json(f"cannot create parent dir: {Path(target).parent}", 2, -1, -1)


def process_exists(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def write_our_pid() -> None:
    global _owns_lock
    try:
        PID_FILE.write_text(f"{os.getpid()}\n", encoding="utf-8")
        write_lock_metadata()
    except OSError:
        remove_lock_files()
        fail_json(f"cannot write lock files in: {LOCK_DIR}", 2, -1, -1)
    _owns_lock = True


def acquire_lock() -> None:
    try:
        BASE_DIR_PATH.mkdir(parents=True, exist_ok=True)
        LOCKS_DIR.mkdir(parents=True, exist_ok=True)
    except OSError:
        fail_json(f"cannot create base dir: {BASE_DIR_PATH}", 2, -1, -1)

    try:
        os.mkdir(LOCK_DIR)
        write_our_pid()
        return
    except FileExistsError:
        pass
    except OSError:
        fail_json(f"cannot create lock dir: {LOCK_DIR}", 2, -1, -1)

    existing_pid: Optional[int] = None
    if PID_FILE.exists():
        try:
            raw = PID_FILE.read_text(encoding="utf-8", errors="replace").strip()
            if raw.isdigit():
                existing_pid = int(raw)
        except OSError:
            existing_pid = None

    current_lock_age = lock_age_sec()

    if current_lock_age > LOCK_MAX_AGE_SEC:
        remove_lock_files()
        try:
            os.mkdir(LOCK_DIR)
            write_our_pid()
            return
        except FileExistsError:
            pass
        except OSError:
            fail_json(f"cannot recreate lock dir: {LOCK_DIR}", 2, -1, -1)

    if existing_pid is not None and process_exists(existing_pid):
        print_json(
            "busy",
            4,
            -1,
            -1,
            "another instance is already running for this local/remote pair",
            0,
            0,
            0,
            0,
            0,
            existing_pid,
            current_lock_age,
        )
        raise SystemExit(4)

    remove_lock_files()

    try:
        os.mkdir(LOCK_DIR)
        write_our_pid()
        return
    except FileExistsError:
        pass
    except OSError:
        fail_json(f"cannot recreate lock dir: {LOCK_DIR}", 2, -1, -1)

    existing_pid = None
    if PID_FILE.exists():
        try:
            raw = PID_FILE.read_text(encoding="utf-8", errors="replace").strip()
            if raw.isdigit():
                existing_pid = int(raw)
        except OSError:
            existing_pid = None

    print_json(
        "busy",
        4,
        -1,
        -1,
        "could not acquire lock for this local/remote pair",
        0,
        0,
        0,
        0,
        0,
        existing_pid,
        lock_age_sec(),
    )
    raise SystemExit(4)


def validate_inputs() -> None:
    if shutil.which(RCLONE_BIN) is None:
        fail_json(f"rclone not found: {RCLONE_BIN}", 2, -1, -1)
    if not LOCAL_DIR:
        fail_json("missing local_dir argument", 2, -1, -1)
    if not REMOTE_PATH:
        fail_json("missing remote_path argument", 2, -1, -1)
    if not LOG_FILE:
        fail_json("missing log_file argument", 2, -1, -1)
    if not Path(LOCAL_DIR).is_dir():
        fail_json(f"local dir not found: {LOCAL_DIR}", 2, -1, -1)


def run_sync() -> int:
    command = [
        RCLONE_BIN,
        "sync",
        LOCAL_DIR,
        REMOTE_PATH,
        "--checksum",
        *build_rclone_common_args(),
    ]

    with SYNC_STDOUT_FILE.open("wb") as stdout_fh, SYNC_STDERR_FILE.open("wb") as stderr_fh:
        completed = subprocess.run(command, stdout=stdout_fh, stderr=stderr_fh, check=False)
    return completed.returncode


def run_check() -> int:
    command = [
        RCLONE_BIN,
        "check",
        LOCAL_DIR,
        REMOTE_PATH,
        "--checksum",
        "--combined",
        str(COMBINED_FILE),
        *build_rclone_common_args(),
    ]

    with CHECK_STDOUT_FILE.open("wb") as stdout_fh, CHECK_STDERR_FILE.open("wb") as stderr_fh:
        completed = subprocess.run(command, stdout=stdout_fh, stderr=stderr_fh, check=False)
    return completed.returncode


def main() -> int:
    validate_inputs()
    ensure_parent_dir(LOG_FILE)
    acquire_lock()

    sync_rc = run_sync()
    if sync_rc != 0:
        fail_json("sync failed", 3, sync_rc, -1)

    check_rc = run_check()

    if not COMBINED_FILE.exists():
        fail_json("combined report not created", 3, sync_rc, check_rc)

    match_count = count_combined_prefix("=", COMBINED_FILE)
    missing_on_dst_count = count_combined_prefix("+", COMBINED_FILE)
    missing_on_src_count = count_combined_prefix("-", COMBINED_FILE)
    differ_count = count_combined_prefix("*", COMBINED_FILE)
    error_count = count_combined_prefix("!", COMBINED_FILE)

    if error_count > 0:
        print_json(
            "error",
            3,
            sync_rc,
            check_rc,
            "sync completed, but check reported read/hash/backend errors",
            match_count,
            missing_on_dst_count,
            missing_on_src_count,
            differ_count,
            error_count,
            None,
            0,
        )
        return 3

    if missing_on_dst_count > 0 or missing_on_src_count > 0 or differ_count > 0:
        print_json(
            "different",
            1,
            sync_rc,
            check_rc,
            "sync completed, but verification found differences",
            match_count,
            missing_on_dst_count,
            missing_on_src_count,
            differ_count,
            error_count,
            None,
            0,
        )
        return 1

    if check_rc == 0:
        print_json(
            "ok",
            0,
            sync_rc,
            check_rc,
            "sync and check completed successfully",
            match_count,
            missing_on_dst_count,
            missing_on_src_count,
            differ_count,
            error_count,
            None,
            0,
        )
        return 0

    print_json(
        "error",
        3,
        sync_rc,
        check_rc,
        "sync completed, but check returned non-zero without reportable diffs",
        match_count,
        missing_on_dst_count,
        missing_on_src_count,
        differ_count,
        error_count,
        None,
        0,
    )
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
