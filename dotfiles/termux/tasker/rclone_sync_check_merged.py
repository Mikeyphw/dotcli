#!/data/data/com.termux/files/usr/bin/env python3
# FILE: rclone_sync_check.py

from __future__ import annotations

import argparse
import atexit
import fnmatch
import glob
import hashlib
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
import importlib.util
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional


SCRIPT_NAME = Path(sys.argv[0]).name
STAMP = time.strftime("%Y%m%d-%H%M%S")

RCLONE_BIN = os.environ.get("RCLONE_BIN", "rclone")
WORK_DIR = os.environ.get("WORK_DIR", os.environ.get("BASE_DIR", "/sdcard/Tasker/rclone-check"))
LOCK_MAX_AGE_SEC_RAW = os.environ.get("LOCK_MAX_AGE_SEC", "21600")
CLEANUP_MAX_AGE_SEC_RAW = os.environ.get("CLEANUP_MAX_AGE_SEC", "604800")
LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")
MAX_PATHS_RAW = os.environ.get("MAX_PATHS", "100")
RCLONE_JOBS_RAW = os.environ.get("RCLONE_JOBS", "4")
RCLONE_FAST_LIST = os.environ.get("RCLONE_FAST_LIST", "0")
COPY_PRECHECK_RAW = os.environ.get("COPY_PRECHECK", "0")
RCLONE_EXCLUDES = os.environ.get("RCLONE_EXCLUDES", "")
AN_ID = os.environ.get("AN_ID", "rclone_sync_check")
AN_STATUS_BAR_ICON = os.environ.get("AN_STATUS_BAR_ICON", "ic_action_done")
AN_GROUPING = os.environ.get("AN_GROUPING", "rclone_sync_check")
AN_CATEGORY_ID = os.environ.get("AN_CATEGORY_ID", "rclone_sync_check")
AN_TASKER_PREFIX = os.environ.get("AN_TASKER_PREFIX", "an_")
AN_COMPACT = os.environ.get("AN_COMPACT", "1")

BASE_DIR_PATH = Path(WORK_DIR)
LOCKS_DIR = BASE_DIR_PATH / "locks"

COMMAND = ""
REMOTE_PATH = ""
LOG_FILE = ""
SOURCES: list[str] = []
INCLUDE_GLOBS: list[str] = []
INCLUDE_REGEXES: list[str] = []
EXCLUDES: list[str] = []
LOCK_MAX_AGE_SEC = 21600
CLEANUP_MAX_AGE_SEC = 604800
MAX_PATHS = 100
JOBS = 4
USE_FAST_LIST = False
DRY_RUN = False
COPY_PRECHECK = False

COPY_COUNTS: dict[str, int] = {
    "planned": 0,
    "dry_run": 0,
    "already_present": 0,
    "copied": 0,
    "verified": 0,
    "failed": 0,
}

COMBINED_LOCK = threading.Lock()
COPY_COUNTS_LOCK = threading.Lock()

LOCK_KEY = ""
LOCK_DIR = LOCKS_DIR / "unknown.lock"
PID_FILE = LOCK_DIR / "pid"
LOCK_INFO_FILE = LOCK_DIR / "job.json"

COMBINED_FILE = BASE_DIR_PATH / f"combined-{STAMP}.txt"
SYNC_STDOUT_FILE = BASE_DIR_PATH / f"sync-stdout-{STAMP}.txt"
SYNC_STDERR_FILE = BASE_DIR_PATH / f"sync-stderr-{STAMP}.txt"
CHECK_STDOUT_FILE = BASE_DIR_PATH / f"check-stdout-{STAMP}.txt"
CHECK_STDERR_FILE = BASE_DIR_PATH / f"check-stderr-{STAMP}.txt"
JOB_LOGS_DIR = BASE_DIR_PATH / f"job-logs-{STAMP}"

_owns_lock = False


@dataclass(frozen=True)
class CopyItem:
    local_file: Path
    remote_file: str
    display_path: str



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
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(module_name, None)
        raise
    return module


try:
    generic = load_helper_module("autonotification_generic_helper.py", "autonotification_generic")
except Exception as exc:
    sys.stdout.write(
        json.dumps(
            {
                "status": "error",
                "script_rc": 2,
                "sync_rc": -1,
                "check_rc": -1,
                "rclone_rc": -1,
                "message": f"failed to load autonotification generic helper: {exc}",
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        + "\n"
    )
    raise SystemExit(2)

_REQUIRED_GENERIC_ATTRS = (
    "html_escape",
    "build_autonotification_fields",
    "prefix_tasker_fields",
    "export_tasker_tsv",
    "ordered_tasker_field_names",
    "legacy_var_transport",
    "DEFAULT_FIELD_ORDER",
    "DEFAULT_DESCRIPTIVE_TASKER_NAME_MAP",
)
missing_attrs = [name for name in _REQUIRED_GENERIC_ATTRS if not hasattr(generic, name)]
if missing_attrs:
    sys.stdout.write(
        json.dumps(
            {
                "status": "error",
                "script_rc": 2,
                "sync_rc": -1,
                "check_rc": -1,
                "rclone_rc": -1,
                "message": "generic helper missing required attributes: " + ", ".join(missing_attrs),
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        + "\n"
    )
    raise SystemExit(2)

html_escape = generic.html_escape
DEFAULT_FIELD_ORDER: Sequence[str] = tuple(generic.DEFAULT_FIELD_ORDER)
TASKER_NAME_MAP: Mapping[str, str] = dict(generic.DEFAULT_DESCRIPTIVE_TASKER_NAME_MAP)

STATUS_META: Dict[str, Dict[str, str]] = {
    "ok": {
        "emoji": "✅",
        "label": "Transfer complete",
        "color": "#4CAF50",
        "tone": "Everything copied and verified successfully.",
        "action": "No action needed.",
    },
    "different": {
        "emoji": "⚠️",
        "label": "Transfer needs review",
        "color": "#FF9800",
        "tone": "The operation finished, but verification found differences.",
        "action": "Review the files below before assuming the backup is clean.",
    },
    "busy": {
        "emoji": "⏳",
        "label": "Transfer already running",
        "color": "#03A9F4",
        "tone": "Another operation is already active for this source and remote.",
        "action": "No action needed unless this stays stuck for a long time.",
    },
    "error": {
        "emoji": "❌",
        "label": "Transfer failed",
        "color": "#F44336",
        "tone": "Something went wrong during transfer or verification.",
        "action": "Open the rclone log for the exact failure reason.",
    },
}


@dataclass(frozen=True, slots=True)
class AutoNotificationPayload:
    fields: Dict[str, str]
    field_order: List[str]
    tasker_fields: Dict[str, str]
    tasker_tsv: str
    legacy: Dict[str, str]

    def as_dict(self) -> Dict[str, object]:
        return {
            "fields": dict(self.fields),
            "field_order": list(self.field_order),
            "tasker_fields": dict(self.tasker_fields),
            "tasker_tsv": self.tasker_tsv,
            "legacy": dict(self.legacy),
        }


def _status_meta(status: str) -> Dict[str, str]:
    return STATUS_META.get(
        status,
        {
            "emoji": "ℹ️",
            "label": status.replace("_", " ").title(),
            "color": "#9E9E9E",
            "tone": "Transfer status is available.",
            "action": "Review the details below.",
        },
    )


def _plural(count: int, singular: str, plural: str | None = None) -> str:
    if count == 1:
        return f"1 {singular}"
    return f"{count} {plural or singular + 's'}"


def _summary_items(
    match_count: int,
    missing_on_dst_count: int,
    missing_on_src_count: int,
    differ_count: int,
    error_count: int,
) -> List[str]:
    items: List[str] = []

    if match_count > 0:
        items.append(f"✅ {_plural(match_count, 'file')} verified")

    if missing_on_dst_count > 0:
        items.append(f"☁️ {_plural(missing_on_dst_count, 'file')} missing from remote")

    if missing_on_src_count > 0:
        items.append(f"📱 {_plural(missing_on_src_count, 'file')} missing from phone")

    if differ_count > 0:
        items.append(f"🔁 {_plural(differ_count, 'file')} changed")

    if error_count > 0:
        items.append(f"🚫 {_plural(error_count, 'error')}")

    return items


def _summary_text(
    match_count: int,
    missing_on_dst_count: int,
    missing_on_src_count: int,
    differ_count: int,
    error_count: int,
) -> str:
    items = _summary_items(
        match_count,
        missing_on_dst_count,
        missing_on_src_count,
        differ_count,
        error_count,
    )
    return " · ".join(items) if items else "No file details were reported."


def _copy_summary_text(copy_counts: Mapping[str, int] | None, dry_run: bool) -> str:
    if not copy_counts:
        return ""

    planned = copy_counts.get("planned", 0)
    dry_run_count = copy_counts.get("dry_run", 0)
    already_present = copy_counts.get("already_present", 0)
    copied = copy_counts.get("copied", 0)
    verified = copy_counts.get("verified", 0)
    failed = copy_counts.get("failed", 0)

    parts: List[str] = []

    if dry_run:
        parts.append(f"🧪 {_plural(dry_run_count or planned, 'file')} would be copied")
        return " · ".join(parts)

    if copied > 0:
        parts.append(f"⬆️ {_plural(copied, 'file')} copied")

    if already_present > 0:
        parts.append(f"✅ {_plural(already_present, 'file')} already there")

    if verified > 0:
        parts.append(f"🔐 {_plural(verified, 'file')} verified")

    if failed > 0:
        parts.append(f"🚫 {_plural(failed, 'file')} failed")

    return " · ".join(parts)


def status_label(status: str) -> str:
    return _status_meta(status)["label"]


def status_color(status: str) -> str:
    return _status_meta(status)["color"]


def build_title(status: str, *, dry_run: bool = False) -> str:
    if dry_run:
        return "🧪 Dry run complete"
    meta = _status_meta(status)
    return f"{meta['emoji']} {meta['label']}"


def build_text(
    status: str,
    match_count: int,
    missing_on_dst_count: int,
    missing_on_src_count: int,
    differ_count: int,
    error_count: int,
    copy_counts: Mapping[str, int] | None = None,
    dry_run: bool = False,
) -> str:
    meta = _status_meta(status)
    copy_summary = _copy_summary_text(copy_counts, dry_run)

    if copy_summary:
        if dry_run:
            return f"Preview only. {copy_summary}"
        return f"{meta['tone']} {copy_summary}"

    if status == "busy":
        return meta["tone"]

    return (
        f"{meta['tone']} "
        f"{_summary_text(match_count, missing_on_dst_count, missing_on_src_count, differ_count, error_count)}"
    )


def build_toast_text(
    status: str,
    match_count: int,
    missing_on_dst_count: int,
    missing_on_src_count: int,
    differ_count: int,
    error_count: int,
    copy_counts: Mapping[str, int] | None = None,
    dry_run: bool = False,
) -> str:
    meta = _status_meta(status)
    copy_summary = _copy_summary_text(copy_counts, dry_run)

    if copy_summary:
        if dry_run:
            return f"🧪 Dry run complete — {copy_summary}"
        if status == "ok":
            return f"{meta['emoji']} Copy complete — {copy_summary}"
        if status == "different":
            return f"{meta['emoji']} Copy needs review — {copy_summary}"
        if status == "error":
            return f"{meta['emoji']} Copy failed — {copy_summary}"

    summary = _summary_text(
        match_count,
        missing_on_dst_count,
        missing_on_src_count,
        differ_count,
        error_count,
    )

    if status == "ok":
        return f"{meta['emoji']} Transfer complete — {summary}"

    if status == "busy":
        return f"{meta['emoji']} Transfer skipped — already running"

    if status == "different":
        return f"{meta['emoji']} Transfer needs review — {summary}"

    if status == "error":
        return f"{meta['emoji']} Transfer failed — {summary}"

    return f"{meta['emoji']} {meta['label']} — {summary}"


def build_toast_html(
    status: str,
    match_count: int,
    missing_on_dst_count: int,
    missing_on_src_count: int,
    differ_count: int,
    error_count: int,
    copy_counts: Mapping[str, int] | None = None,
    dry_run: bool = False,
) -> str:
    title = html_escape(build_title(status, dry_run=dry_run))
    color = status_color(status)
    meta = _status_meta(status)
    copy_summary = _copy_summary_text(copy_counts, dry_run)

    if copy_summary:
        summary = html_escape(copy_summary)
        tone = "Preview only. Nothing was copied." if dry_run else meta["tone"]
    else:
        summary = html_escape(
            _summary_text(
                match_count,
                missing_on_dst_count,
                missing_on_src_count,
                differ_count,
                error_count,
            )
        )
        tone = meta["tone"]

    return (
        f'<font color="{color}"><b>{title}</b></font><br>'
        f"{html_escape(tone)}<br>"
        f"<small>{summary}</small>"
    )


def _append_path_section(
    parts: List[str],
    title: str,
    emoji: str,
    items: List[str],
    total_count: int,
    max_paths: int,
) -> None:
    if total_count <= 0:
        return

    parts.append(f"<br><br><b>{emoji} {html_escape(title)}</b><br>")

    visible_items = items[:max_paths]

    if visible_items:
        parts.append("<br>".join(f"• {html_escape(item)}" for item in visible_items))
    else:
        parts.append("No paths were included in the report.")

    hidden_count = total_count - len(visible_items)
    if hidden_count > 0:
        parts.append(f"<br>…and {hidden_count} more")


def build_text_expanded(
    status: str,
    message: str,
    local_dir: str,
    remote_path: str,
    match_count: int,
    missing_on_dst_count: int,
    missing_on_src_count: int,
    differ_count: int,
    error_count: int,
    missing_on_dst_paths: List[str],
    missing_on_src_paths: List[str],
    differ_paths: List[str],
    error_paths: List[str],
    max_paths: int,
    copy_counts: Mapping[str, int] | None = None,
    dry_run: bool = False,
) -> str:
    meta = _status_meta(status)
    title = html_escape(build_title(status, dry_run=dry_run))
    color = status_color(status)
    summary = html_escape(
        _summary_text(
            match_count,
            missing_on_dst_count,
            missing_on_src_count,
            differ_count,
            error_count,
        )
    )
    copy_summary = _copy_summary_text(copy_counts, dry_run)

    parts = [
        f'<b><font color="{color}">{title}</font></b><br>',
        f"{html_escape('Preview only. Nothing was copied.' if dry_run else meta['tone'])}<br><br>",
        f"<b>☁️ Remote:</b> {html_escape(remote_path)}<br>",
        f"<b>📱 Source:</b> {html_escape(local_dir)}<br><br>",
        f"<b>Summary:</b><br>{html_escape(copy_summary) if copy_summary else summary}",
    ]

    if message:
        parts.extend(["<br><br>", f"<b>Details:</b><br>{html_escape(message)}"])

    _append_path_section(parts, "Missing from remote", "☁️", missing_on_dst_paths, missing_on_dst_count, max_paths)
    _append_path_section(parts, "Missing from phone", "📱", missing_on_src_paths, missing_on_src_count, max_paths)
    _append_path_section(parts, "Changed files", "🔁", differ_paths, differ_count, max_paths)
    _append_path_section(parts, "Errors", "🚫", error_paths, error_count, max_paths)

    next_step = (
        "Check the preview list before running without --dry-run."
        if dry_run
        else meta["action"]
    )
    parts.extend(["<br><br>", f"<b>Next step:</b> {html_escape(next_step)}"])
    return "".join(parts)


def _ordered_tasker_field_names(
    tasker_fields: Mapping[str, str],
    *,
    prefix: str,
) -> List[str]:
    ordered = [f"{prefix}{name}" for name in DEFAULT_FIELD_ORDER if f"{prefix}{name}" in tasker_fields]
    remaining = [name for name in tasker_fields if name not in ordered]
    return ordered + remaining


def build_autonotification_payload(
    *,
    status: str,
    message: str,
    local_dir: str,
    remote_path: str,
    match_count: int,
    missing_on_dst_count: int,
    missing_on_src_count: int,
    differ_count: int,
    error_count: int,
    missing_on_dst_paths: List[str],
    missing_on_src_paths: List[str],
    differ_paths: List[str],
    error_paths: List[str],
    max_paths: int,
    an_id: str,
    an_status_bar_icon: str,
    an_grouping: str,
    an_category_id: str,
    copy_counts: Mapping[str, int] | None = None,
    dry_run: bool = False,
    tasker_prefix: str = "an_",
    compact: bool = True,
) -> AutoNotificationPayload:
    title = build_title(status, dry_run=dry_run)
    text = build_text(
        status,
        match_count,
        missing_on_dst_count,
        missing_on_src_count,
        differ_count,
        error_count,
        copy_counts,
        dry_run,
    )
    text_expanded = build_text_expanded(
        status=status,
        message=message,
        local_dir=local_dir,
        remote_path=remote_path,
        match_count=match_count,
        missing_on_dst_count=missing_on_dst_count,
        missing_on_src_count=missing_on_src_count,
        differ_count=differ_count,
        error_count=error_count,
        missing_on_dst_paths=missing_on_dst_paths,
        missing_on_src_paths=missing_on_src_paths,
        differ_paths=differ_paths,
        error_paths=error_paths,
        max_paths=max_paths,
        copy_counts=copy_counts,
        dry_run=dry_run,
    )

    fields = generic.build_autonotification_fields(
        notification_id=an_id,
        title=title,
        text=text,
        text_expanded=text_expanded,
        subtext=remote_path,
        ticker=title,
        status_bar_icon_manual=an_status_bar_icon,
        background_color=status_color(status),
        grouping=an_grouping,
        category_id=an_category_id,
        use_html=True,
    )
    field_order = list(DEFAULT_FIELD_ORDER)
    tasker_fields = generic.prefix_tasker_fields(
        fields,
        prefix=tasker_prefix,
        field_order=field_order,
        compact=compact,
        tasker_name_map=TASKER_NAME_MAP,
    )
    tasker_tsv = generic.export_tasker_tsv(
        tasker_fields,
        field_order=generic.ordered_tasker_field_names(
            tasker_fields,
            field_names=field_order,
            prefix=tasker_prefix,
            tasker_name_map=TASKER_NAME_MAP,
        ),
    )

    return AutoNotificationPayload(
        fields=fields,
        field_order=field_order,
        tasker_fields=tasker_fields,
        tasker_tsv=tasker_tsv,
        legacy=generic.legacy_var_transport(fields, field_order=field_order),
    )


def build_autonotification_payload_dict(**kwargs: object) -> Dict[str, object]:
    return build_autonotification_payload(**kwargs).as_dict()


def basic_fail_json(message: str, script_rc: int = 2, sync_rc: int = -1, check_rc: int = -1) -> None:
    sys.stdout.write(
        json.dumps(
            {
                "status": "error",
                "script_rc": script_rc,
                "sync_rc": sync_rc,
                "check_rc": check_rc,
                "rclone_rc": check_rc if check_rc != -1 else sync_rc,
                "message": message,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        + "\n"
    )
    sys.stdout.flush()
    raise SystemExit(script_rc)


def parse_non_negative_int(name: str, raw: str) -> int:
    if not raw.isdigit():
        basic_fail_json(f"{name} must be a non-negative integer", 2, -1, -1)
    return int(raw)


def parse_positive_int(name: str, raw: str) -> int:
    value = parse_non_negative_int(name, raw)
    if value < 1:
        basic_fail_json(f"{name} must be at least 1", 2, -1, -1)
    return value


def increment_copy_count(name: str, amount: int = 1) -> None:
    with COPY_COUNTS_LOCK:
        COPY_COUNTS[name] += amount


def is_trueish(raw: str) -> bool:
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def parse_excludes(raw: str) -> list[str]:
    if not raw.strip():
        return []
    return [item.strip() for item in raw.splitlines() if item.strip()]


def build_lock_key(command: str, sources: list[str], remote_path: str) -> str:
    source_part = "|".join(
        str(Path(src.rstrip("*").rstrip("/") or ".").expanduser().resolve())
        for src in sources
    )
    raw = f"{command}::{source_part}::{remote_path}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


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
            if line.startswith(target) and len(results) < limit:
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


def append_combined(prefix: str, path: str) -> None:
    COMBINED_FILE.parent.mkdir(parents=True, exist_ok=True)

    with COMBINED_LOCK:
        with COMBINED_FILE.open("a", encoding="utf-8") as fh:
            fh.write(f"{prefix} {path}\n")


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
        "command": COMMAND,
        "lock_key": LOCK_KEY,
        "source": SOURCES[0] if len(SOURCES) == 1 else "",
        "sources": SOURCES,
        "remote_path": REMOTE_PATH,
        "dry_run": DRY_RUN,
        "copy_precheck": COPY_PRECHECK,
        "jobs": JOBS,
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
    copy_counts = COPY_COUNTS if COMMAND == "copy" else None
    autonotification_payload = build_autonotification_payload(
        status=status,
        message=message,
        local_dir=", ".join(SOURCES),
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
        copy_counts=copy_counts,
        dry_run=DRY_RUN,
        tasker_prefix=AN_TASKER_PREFIX,
        compact=is_trueish(AN_COMPACT),
    )

    payload = {
        "status": status,
        "script_rc": script_rc,
        "sync_rc": sync_rc,
        "check_rc": check_rc,
        "rclone_rc": check_rc if check_rc != -1 else sync_rc,
        "message": message,
        "toast_text": build_toast_text(
            status,
            match_count,
            missing_on_dst_count,
            missing_on_src_count,
            differ_count,
            error_count,
            copy_counts,
            DRY_RUN,
        ),
        "toast_html": build_toast_html(
            status,
            match_count,
            missing_on_dst_count,
            missing_on_src_count,
            differ_count,
            error_count,
            copy_counts,
            DRY_RUN,
        ),
        "command": COMMAND,
        "source": SOURCES[0] if len(SOURCES) == 1 else "",
        "sources": SOURCES,
        "remote_path": REMOTE_PATH,
        "log_file": LOG_FILE,
        "log_level": LOG_LEVEL,
        "fast_list": USE_FAST_LIST,
        "dry_run": DRY_RUN,
        "copy_precheck": COPY_PRECHECK,
        "jobs": JOBS,
        "excludes": EXCLUDES,
        "include_globs": INCLUDE_GLOBS,
        "include_regexes": INCLUDE_REGEXES,
        "work_dir": str(BASE_DIR_PATH),
        "locks_dir": str(LOCKS_DIR),
        "lock_key": LOCK_KEY,
        "lock_dir": str(LOCK_DIR),
        "pid_file": str(PID_FILE),
        "lock_info_file": str(LOCK_INFO_FILE),
        "lock_max_age_sec": LOCK_MAX_AGE_SEC,
        "cleanup_max_age_sec": CLEANUP_MAX_AGE_SEC,
        "lock_age_sec": current_lock_age_sec,
        "max_paths": MAX_PATHS,
        "active_pid": active_pid,
        "combined_file": str(COMBINED_FILE),
        "sync_stdout_file": str(SYNC_STDOUT_FILE),
        "sync_stderr_file": str(SYNC_STDERR_FILE),
        "check_stdout_file": str(CHECK_STDOUT_FILE),
        "check_stderr_file": str(CHECK_STDERR_FILE),
        "job_logs_dir": str(JOB_LOGS_DIR),
        "counts": {
            "match": match_count,
            "missing_on_dst": missing_on_dst_count,
            "missing_on_src": missing_on_src_count,
            "differ": differ_count,
            "error": error_count,
        },
        "copy_counts": COPY_COUNTS if COMMAND == "copy" else {},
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
        "autonotification": autonotification_payload.as_dict(),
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
        Path(target).expanduser().parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        fail_json(f"cannot create parent dir: {Path(target).parent}", 2, -1, -1)


def process_exists(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def cleanup_stale_lock_dirs(now: float) -> None:
    if not LOCKS_DIR.exists():
        return

    for lock_dir in LOCKS_DIR.glob("*.lock"):
        try:
            pid_file = lock_dir / "pid"
            lock_age = now - lock_dir.stat().st_mtime

            if pid_file.exists():
                raw_pid = pid_file.read_text(encoding="utf-8", errors="replace").strip()
                if raw_pid.isdigit() and process_exists(int(raw_pid)):
                    continue

            if lock_age <= CLEANUP_MAX_AGE_SEC:
                continue

            for child in lock_dir.iterdir():
                if child.is_file():
                    child.unlink()

            lock_dir.rmdir()
        except OSError:
            pass


def cleanup_old_work_files() -> None:
    if CLEANUP_MAX_AGE_SEC <= 0:
        return

    if not BASE_DIR_PATH.exists():
        return

    now = time.time()
    file_prefixes = (
        "combined-",
        "sync-stdout-",
        "sync-stderr-",
        "check-stdout-",
        "check-stderr-",
        "precheck-",
        "verify-",
    )

    for path in BASE_DIR_PATH.iterdir():
        try:
            if path.is_file() and path.name.startswith(file_prefixes):
                age_sec = now - path.stat().st_mtime
                if age_sec > CLEANUP_MAX_AGE_SEC:
                    path.unlink()
                continue

            if path.is_dir() and path.name.startswith("job-logs-"):
                age_sec = now - path.stat().st_mtime
                if age_sec > CLEANUP_MAX_AGE_SEC:
                    shutil.rmtree(path, ignore_errors=True)
        except OSError:
            pass

    cleanup_stale_lock_dirs(now)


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
        fail_json(f"cannot create work dir: {BASE_DIR_PATH}", 2, -1, -1)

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
            "another instance is already running for this command/source/remote set",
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

    print_json(
        "busy",
        4,
        -1,
        -1,
        "could not acquire lock",
        0,
        0,
        0,
        0,
        0,
        existing_pid,
        lock_age_sec(),
    )
    raise SystemExit(4)


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=SCRIPT_NAME,
        description="Run rclone sync/check or copy/check.",
    )

    parser.add_argument(
        "command",
        choices=["sync", "copy"],
        help="Operation to run.",
    )
    parser.add_argument(
        "-s",
        "--source",
        action="append",
        default=[],
        help=(
            "Source path. For sync: pass exactly one local directory. "
            "For copy: repeat for multiple files/directories."
        ),
    )
    parser.add_argument(
        "-r",
        "--remote-path",
        default=os.environ.get("REMOTE_PATH", ""),
        required=not bool(os.environ.get("REMOTE_PATH", "")),
        help="Remote destination path.",
    )
    parser.add_argument(
        "-o",
        "--log-file",
        default=os.environ.get("LOG_FILE", ""),
        required=not bool(os.environ.get("LOG_FILE", "")),
        help="rclone log file path.",
    )
    parser.add_argument(
        "-w",
        "--work-dir",
        "--base-dir",
        dest="work_dir",
        default=WORK_DIR,
        help="Directory for reports, temporary check files, and locks.",
    )
    parser.add_argument(
        "-c",
        "--cleanup-max-age-sec",
        default=CLEANUP_MAX_AGE_SEC_RAW,
        help="Delete generated report/temp files older than this many seconds. Use 0 to disable.",
    )
    parser.add_argument(
        "-n",
        "--dry-run",
        action="store_true",
        help="Preview what would be synced/copied without changing the remote.",
    )
    parser.add_argument(
        "--copy-precheck",
        action="store_true",
        default=is_trueish(COPY_PRECHECK_RAW),
        help=(
            "In copy mode, check whether each destination already matches before copying. "
            "Default is off to avoid noisy expected-missing errors for new files."
        ),
    )
    parser.add_argument(
        "-v",
        "--log-level",
        default=LOG_LEVEL,
        help="rclone log level.",
    )
    parser.add_argument(
        "-a",
        "--lock-max-age-sec",
        default=LOCK_MAX_AGE_SEC_RAW,
        help="Maximum lock age before treating it as stale.",
    )
    parser.add_argument(
        "-m",
        "--max-paths",
        default=MAX_PATHS_RAW,
        help="Maximum paths to include in JSON/notification output.",
    )
    parser.add_argument(
        "-j",
        "--jobs",
        default=RCLONE_JOBS_RAW,
        help="Copy-mode parallel jobs. Default: 4. Use 1 for sequential copy/check.",
    )
    parser.add_argument(
        "-R",
        "--rclone-bin",
        default=RCLONE_BIN,
        help="rclone binary name or absolute path.",
    )
    parser.add_argument(
        "-F",
        "--fast-list",
        action="store_true",
        default=is_trueish(RCLONE_FAST_LIST),
        help="Pass --fast-list to rclone.",
    )
    parser.add_argument(
        "-x",
        "--exclude",
        action="append",
        default=[],
        help="rclone exclude pattern. Repeat for multiple excludes.",
    )
    parser.add_argument(
        "-g",
        "--glob",
        action="append",
        default=[],
        help="Copy-mode include glob. Example: -g '*.jpg'.",
    )
    parser.add_argument(
        "-e",
        "--regex",
        action="append",
        default=[],
        help="Copy-mode include regex. Example: -e '\\.(jpg|png)$'.",
    )

    return parser


def apply_args(args: argparse.Namespace) -> None:
    global RCLONE_BIN
    global BASE_DIR_PATH
    global LOCKS_DIR
    global COMMAND
    global REMOTE_PATH
    global LOG_FILE
    global SOURCES
    global INCLUDE_GLOBS
    global INCLUDE_REGEXES
    global EXCLUDES
    global LOCK_MAX_AGE_SEC
    global CLEANUP_MAX_AGE_SEC
    global MAX_PATHS
    global JOBS
    global USE_FAST_LIST
    global DRY_RUN
    global COPY_PRECHECK
    global LOCK_KEY
    global LOCK_DIR
    global PID_FILE
    global LOCK_INFO_FILE
    global COMBINED_FILE
    global SYNC_STDOUT_FILE
    global SYNC_STDERR_FILE
    global CHECK_STDOUT_FILE
    global CHECK_STDERR_FILE
    global JOB_LOGS_DIR
    global LOG_LEVEL

    RCLONE_BIN = args.rclone_bin
    COMMAND = args.command
    REMOTE_PATH = args.remote_path
    LOG_FILE = args.log_file
    SOURCES = args.source
    INCLUDE_GLOBS = args.glob
    INCLUDE_REGEXES = args.regex
    LOG_LEVEL = args.log_level
    USE_FAST_LIST = bool(args.fast_list)
    DRY_RUN = bool(args.dry_run)
    COPY_PRECHECK = bool(args.copy_precheck)
    EXCLUDES = parse_excludes(RCLONE_EXCLUDES) + list(args.exclude)
    LOCK_MAX_AGE_SEC = parse_non_negative_int("LOCK_MAX_AGE_SEC", args.lock_max_age_sec)
    CLEANUP_MAX_AGE_SEC = parse_non_negative_int("CLEANUP_MAX_AGE_SEC", args.cleanup_max_age_sec)
    MAX_PATHS = parse_non_negative_int("MAX_PATHS", args.max_paths)
    JOBS = parse_positive_int("RCLONE_JOBS", args.jobs)

    BASE_DIR_PATH = Path(args.work_dir).expanduser()
    LOCKS_DIR = BASE_DIR_PATH / "locks"

    LOCK_KEY = build_lock_key(COMMAND, SOURCES, REMOTE_PATH)
    LOCK_DIR = LOCKS_DIR / f"{LOCK_KEY}.lock"
    PID_FILE = LOCK_DIR / "pid"
    LOCK_INFO_FILE = LOCK_DIR / "job.json"

    COMBINED_FILE = BASE_DIR_PATH / f"combined-{STAMP}.txt"
    SYNC_STDOUT_FILE = BASE_DIR_PATH / f"sync-stdout-{STAMP}.txt"
    SYNC_STDERR_FILE = BASE_DIR_PATH / f"sync-stderr-{STAMP}.txt"
    CHECK_STDOUT_FILE = BASE_DIR_PATH / f"check-stdout-{STAMP}.txt"
    CHECK_STDERR_FILE = BASE_DIR_PATH / f"check-stderr-{STAMP}.txt"
    JOB_LOGS_DIR = BASE_DIR_PATH / f"job-logs-{STAMP}"


def validate_inputs() -> None:
    if shutil.which(RCLONE_BIN) is None:
        fail_json(f"rclone not found: {RCLONE_BIN}", 2, -1, -1)

    if not REMOTE_PATH:
        fail_json("missing -r/--remote-path", 2, -1, -1)

    if not LOG_FILE:
        fail_json("missing -o/--log-file", 2, -1, -1)

    if not SOURCES:
        fail_json("missing -s/--source", 2, -1, -1)

    if COMMAND == "sync":
        if len(SOURCES) != 1:
            fail_json("sync requires exactly one -s/--source directory", 2, -1, -1)

        source = Path(SOURCES[0]).expanduser()
        if not source.is_dir():
            fail_json(f"sync source dir not found: {SOURCES[0]}", 2, -1, -1)

    if COMMAND == "copy":
        for pattern in INCLUDE_REGEXES:
            try:
                re.compile(pattern)
            except re.error as exc:
                fail_json(f"invalid -e/--regex {pattern!r}: {exc}", 2, -1, -1)


def safe_log_stem(value: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip(".-")
    return clean[:64] or "item"


def copy_job_log_paths(kind: str, item: CopyItem) -> tuple[Path, Path]:
    digest = hashlib.sha256(
        f"{kind}\0{item.local_file}\0{item.remote_file}".encode("utf-8")
    ).hexdigest()[:16]
    stem = f"{kind}-{safe_log_stem(item.display_path)}-{digest}"
    return JOB_LOGS_DIR / f"{stem}.stdout.txt", JOB_LOGS_DIR / f"{stem}.stderr.txt"


def run_command(command: list[str], stdout_file: Path, stderr_file: Path) -> int:
    stdout_file.parent.mkdir(parents=True, exist_ok=True)

    with stdout_file.open("ab") as stdout_fh, stderr_file.open("ab") as stderr_fh:
        stdout_fh.write(("\n$ " + " ".join(command) + "\n").encode("utf-8", errors="replace"))
        stderr_fh.write(("\n$ " + " ".join(command) + "\n").encode("utf-8", errors="replace"))
        completed = subprocess.run(command, stdout=stdout_fh, stderr=stderr_fh, check=False)

    return completed.returncode


def run_sync() -> int:
    command = [
        RCLONE_BIN,
        "sync",
        SOURCES[0],
        REMOTE_PATH,
        "--checksum",
        *build_rclone_common_args(),
    ]

    if DRY_RUN:
        command.append("--dry-run")

    return run_command(command, SYNC_STDOUT_FILE, SYNC_STDERR_FILE)


def run_sync_check() -> int:
    if DRY_RUN:
        append_combined("=", f"dry-run sync preview: {SOURCES[0]} -> {REMOTE_PATH}")
        return 0

    command = [
        RCLONE_BIN,
        "check",
        SOURCES[0],
        REMOTE_PATH,
        "--checksum",
        "--combined",
        str(COMBINED_FILE),
        *build_rclone_common_args(),
    ]

    return run_command(command, CHECK_STDOUT_FILE, CHECK_STDERR_FILE)


def remote_join(base: str, *parts: str) -> str:
    clean_parts = [part.strip("/") for part in parts if part.strip("/")]

    if not clean_parts:
        return base

    return f"{base.rstrip('/')}/{'/'.join(clean_parts)}"


def rclone_parent_path(path: str) -> str:
    clean_path = path.rstrip("/")

    if not clean_path:
        raise ValueError("remote path must not be empty")

    slash_index = clean_path.rfind("/")
    if slash_index >= 0:
        parent = clean_path[:slash_index]
        return parent or "/"

    colon_index = clean_path.rfind(":")
    if colon_index >= 0:
        return clean_path[: colon_index + 1]

    return "."


def has_magic(path_text: str) -> bool:
    return any(char in path_text for char in "*?[")


def is_content_dir_source(raw_source: str) -> bool:
    raw = raw_source.rstrip()
    stripped = raw.rstrip("*").rstrip("/")

    if not raw.endswith("*"):
        return False

    return Path(stripped).expanduser().is_dir()


def normalize_content_dir_path(raw_source: str) -> Path:
    return Path(raw_source.rstrip().rstrip("*").rstrip("/")).expanduser()


def path_matches_filters(relative_path: str) -> bool:
    if not INCLUDE_GLOBS and not INCLUDE_REGEXES:
        return True

    name = Path(relative_path).name

    glob_matches = any(
        fnmatch.fnmatch(relative_path, pattern) or fnmatch.fnmatch(name, pattern)
        for pattern in INCLUDE_GLOBS
    )
    regex_matches = any(
        re.search(pattern, relative_path) or re.search(pattern, name)
        for pattern in INCLUDE_REGEXES
    )

    return glob_matches or regex_matches


def iter_files_from_dir(root: Path) -> list[Path]:
    files: list[Path] = []

    for current_root, dir_names, file_names in os.walk(root):
        dir_names.sort()

        for file_name in sorted(file_names):
            file_path = Path(current_root) / file_name
            if file_path.is_file():
                files.append(file_path)

    return files


def expand_source_candidates(raw_source: str) -> list[Path]:
    if is_content_dir_source(raw_source):
        return [normalize_content_dir_path(raw_source)]

    if has_magic(raw_source):
        matches = sorted(Path(match).expanduser() for match in glob.glob(os.path.expanduser(raw_source)))
        if matches:
            return matches

    return [Path(raw_source).expanduser()]


def build_copy_items_for_source(raw_source: str) -> list[CopyItem]:
    items: list[CopyItem] = []

    if is_content_dir_source(raw_source):
        root = normalize_content_dir_path(raw_source)

        if not root.is_dir():
            fail_json(f"source content directory not found: {raw_source}", 2, -1, -1)

        for file_path in iter_files_from_dir(root):
            relative_path = file_path.relative_to(root).as_posix()

            if path_matches_filters(relative_path):
                items.append(
                    CopyItem(
                        local_file=file_path,
                        remote_file=remote_join(REMOTE_PATH, relative_path),
                        display_path=relative_path,
                    )
                )

        return items

    for candidate in expand_source_candidates(raw_source):
        candidate = candidate.expanduser()

        if candidate.is_file():
            relative_path = candidate.name

            if path_matches_filters(relative_path):
                items.append(
                    CopyItem(
                        local_file=candidate,
                        remote_file=remote_join(REMOTE_PATH, candidate.name),
                        display_path=candidate.name,
                    )
                )
            continue

        if candidate.is_dir():
            root_name = candidate.name

            for file_path in iter_files_from_dir(candidate):
                relative_path = file_path.relative_to(candidate).as_posix()
                display_path = f"{root_name}/{relative_path}"

                if path_matches_filters(display_path):
                    items.append(
                        CopyItem(
                            local_file=file_path,
                            remote_file=remote_join(REMOTE_PATH, display_path),
                            display_path=display_path,
                        )
                    )
            continue

        fail_json(f"source not found: {raw_source}", 2, -1, -1)

    return items


def build_copy_items() -> list[CopyItem]:
    items: list[CopyItem] = []
    seen: set[tuple[str, str]] = set()

    for raw_source in SOURCES:
        for item in build_copy_items_for_source(raw_source):
            key = (str(item.local_file.resolve()), item.remote_file)

            if key in seen:
                continue

            seen.add(key)
            items.append(item)

    return items


def run_file_check(
    local_file: Path,
    remote_file: str,
    combined_file: Optional[Path] = None,
    stdout_file: Optional[Path] = None,
    stderr_file: Optional[Path] = None,
) -> int:
    remote_parent = rclone_parent_path(remote_file)
    command = [
        RCLONE_BIN,
        "check",
        str(local_file),
        remote_parent,
        "--checksum",
        *build_rclone_common_args(),
    ]

    if combined_file is not None:
        command.extend(["--combined", str(combined_file)])

    return run_command(
        command,
        stdout_file or CHECK_STDOUT_FILE,
        stderr_file or CHECK_STDERR_FILE,
    )


def destination_already_matches(item: CopyItem) -> bool:
    temp_combined = BASE_DIR_PATH / f"precheck-{hashlib.sha256(item.remote_file.encode()).hexdigest()[:16]}.txt"
    stdout_file, stderr_file = copy_job_log_paths("precheck", item)

    try:
        temp_combined.unlink(missing_ok=True)
    except TypeError:
        if temp_combined.exists():
            temp_combined.unlink()
    except OSError:
        pass

    rc = run_file_check(
        item.local_file,
        item.remote_file,
        temp_combined,
        stdout_file,
        stderr_file,
    )

    if rc != 0:
        return False

    if not temp_combined.exists():
        return True

    with temp_combined.open("r", encoding="utf-8", errors="replace") as fh:
        return all(line.startswith("= ") for line in fh if line.strip())


def run_copyto(item: CopyItem) -> int:
    stdout_file, stderr_file = copy_job_log_paths("copyto", item)
    command = [
        RCLONE_BIN,
        "copyto",
        str(item.local_file),
        item.remote_file,
        "--checksum",
        *build_rclone_common_args(),
    ]

    return run_command(command, stdout_file, stderr_file)


def combined_has_prefix(file_path: Path, prefixes: set[str]) -> bool:
    if not file_path.exists():
        return False

    with file_path.open("r", encoding="utf-8", errors="replace") as fh:
        for raw_line in fh:
            if raw_line[:1] in prefixes:
                return True

    return False


def run_verified_copy_item(item: CopyItem) -> tuple[bool, int, int]:
    increment_copy_count("planned")

    if DRY_RUN:
        increment_copy_count("dry_run")
        append_combined("=", f"dry-run copy preview: {item.display_path} -> {item.remote_file}")
        return True, 0, 0

    if COPY_PRECHECK and destination_already_matches(item):
        increment_copy_count("already_present")
        increment_copy_count("verified")
        append_combined("=", item.display_path)
        return True, 0, 0

    sync_rc = run_copyto(item)

    if sync_rc != 0:
        increment_copy_count("failed")
        append_combined("!", item.display_path)
        return False, sync_rc, -1

    increment_copy_count("copied")

    temp_combined = BASE_DIR_PATH / f"verify-{hashlib.sha256(item.remote_file.encode()).hexdigest()[:16]}.txt"

    try:
        temp_combined.unlink(missing_ok=True)
    except TypeError:
        if temp_combined.exists():
            temp_combined.unlink()
    except OSError:
        pass

    verify_stdout_file, verify_stderr_file = copy_job_log_paths("verify", item)
    check_rc = run_file_check(
        item.local_file,
        item.remote_file,
        temp_combined,
        verify_stdout_file,
        verify_stderr_file,
    )

    if check_rc == 0 and not combined_has_prefix(temp_combined, {"*", "+", "-", "!"}):
        increment_copy_count("verified")
        append_combined("=", item.display_path)
        return True, sync_rc, check_rc

    increment_copy_count("failed")

    if temp_combined.exists():
        saw_report_line = False

        with temp_combined.open("r", encoding="utf-8", errors="replace") as fh:
            for raw_line in fh:
                line = raw_line.rstrip("\r\n")

                if not line:
                    continue

                saw_report_line = True
                prefix = line[:1]

                if prefix in {"=", "+", "-", "*", "!"}:
                    append_combined(prefix, item.display_path)
                else:
                    append_combined("!", item.display_path)

        if saw_report_line:
            return False, sync_rc, check_rc

    append_combined("!", item.display_path)
    return False, sync_rc, check_rc


def update_worst_copy_rc(
    ok: bool,
    sync_rc: int,
    check_rc: int,
    worst_sync_rc: int,
    worst_check_rc: int,
) -> tuple[int, int]:
    if sync_rc != 0:
        worst_sync_rc = sync_rc

    if check_rc not in {-1, 0}:
        worst_check_rc = check_rc

    if not ok and worst_sync_rc == 0 and worst_check_rc == 0:
        worst_check_rc = 1

    return worst_sync_rc, worst_check_rc


def run_copy() -> tuple[int, int]:
    items = build_copy_items()

    if not items:
        fail_json("no files matched the provided source, glob, or regex filters", 2, -1, -1)

    worst_sync_rc = 0
    worst_check_rc = 0

    if JOBS == 1 or len(items) == 1:
        for item in items:
            ok, sync_rc, check_rc = run_verified_copy_item(item)
            worst_sync_rc, worst_check_rc = update_worst_copy_rc(
                ok,
                sync_rc,
                check_rc,
                worst_sync_rc,
                worst_check_rc,
            )

        return worst_sync_rc, worst_check_rc

    with ThreadPoolExecutor(max_workers=min(JOBS, len(items))) as executor:
        futures = [executor.submit(run_verified_copy_item, item) for item in items]

        for future in as_completed(futures):
            try:
                ok, sync_rc, check_rc = future.result()
            except Exception:
                increment_copy_count("failed")
                ok, sync_rc, check_rc = False, 1, -1

            worst_sync_rc, worst_check_rc = update_worst_copy_rc(
                ok,
                sync_rc,
                check_rc,
                worst_sync_rc,
                worst_check_rc,
            )

    return worst_sync_rc, worst_check_rc


def output_final_status(sync_rc: int, check_rc: int) -> int:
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
            "operation finished, but verification reported read/hash/backend errors",
            match_count,
            missing_on_dst_count,
            missing_on_src_count,
            differ_count,
            error_count,
        )
        return 3

    if missing_on_dst_count > 0 or missing_on_src_count > 0 or differ_count > 0:
        print_json(
            "different",
            1,
            sync_rc,
            check_rc,
            "operation finished, but verification found differences",
            match_count,
            missing_on_dst_count,
            missing_on_src_count,
            differ_count,
            error_count,
        )
        return 1

    if sync_rc == 0 and check_rc == 0:
        print_json(
            "ok",
            0,
            sync_rc,
            check_rc,
            "operation completed and verified successfully",
            match_count,
            missing_on_dst_count,
            missing_on_src_count,
            differ_count,
            error_count,
        )
        return 0

    print_json(
        "error",
        3,
        sync_rc,
        check_rc,
        "operation returned non-zero without reportable diffs",
        match_count,
        missing_on_dst_count,
        missing_on_src_count,
        differ_count,
        error_count,
    )
    return 3


def main() -> int:
    parser = make_parser()
    args = parser.parse_args()
    apply_args(args)

    validate_inputs()
    ensure_parent_dir(LOG_FILE)
    cleanup_old_work_files()
    acquire_lock()

    if COMMAND == "sync":
        sync_rc = run_sync()

        if sync_rc != 0:
            fail_json("sync failed", 3, sync_rc, -1)

        check_rc = run_sync_check()
        return output_final_status(sync_rc, check_rc)

    if COMMAND == "copy":
        sync_rc, check_rc = run_copy()
        return output_final_status(sync_rc, check_rc)

    fail_json(f"unsupported command: {COMMAND}", 2, -1, -1)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
