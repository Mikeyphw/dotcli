#!/usr/bin/env python3

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Dict, List


def _load_generic():
    script_dir = Path(__file__).resolve().parent
    candidates = [
        script_dir / "autonotification_generic_helper.py",
        Path.home() / ".termux" / "tasker" / "autonotification_generic_helper.py",
    ]
    for candidate in candidates:
        if candidate.is_file():
            spec = importlib.util.spec_from_file_location("autonotification_generic", candidate)
            if spec is None or spec.loader is None:
                break
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    raise FileNotFoundError(
        "autonotification_generic_helper.py not found in script directory or ~/.termux/tasker"
    )


generic = _load_generic()
html_escape = generic.html_escape


def status_label(status: str) -> str:
    return {
        "ok": "OK",
        "different": "Needs Attention",
        "busy": "Already Running",
        "error": "Error",
    }.get(status, status.title())


def status_color(status: str) -> str:
    return {
        "ok": "#4CAF50",
        "different": "#FF9800",
        "busy": "#03A9F4",
        "error": "#F44336",
    }.get(status, "#9E9E9E")


def build_title(status: str) -> str:
    return f"Rclone Sync + Check — {status_label(status)}"


def build_text(
    status: str,
    match_count: int,
    missing_on_dst_count: int,
    missing_on_src_count: int,
    differ_count: int,
    error_count: int,
) -> str:
    if status == "ok":
        return f"Sync completed and all {match_count} checked files match."
    if status == "busy":
        return "A previous rclone sync/check is still running."
    if status == "different":
        return (
            f"Sync completed, but verification found {differ_count} changed, "
            f"{missing_on_dst_count} missing on remote, "
            f"{missing_on_src_count} missing locally."
        )
    if status == "error":
        return (
            f"Sync/check finished with problems: {error_count} errors, "
            f"{differ_count} changed, {missing_on_dst_count} missing on remote, "
            f"{missing_on_src_count} missing locally."
        )
    return f"Status: {status}"


def build_toast_text(
    status: str,
    match_count: int,
    missing_on_dst_count: int,
    missing_on_src_count: int,
    differ_count: int,
    error_count: int,
) -> str:
    if status == "ok":
        return f"Sync complete: all {match_count} checked files match."
    if status == "busy":
        return "Sync skipped: another sync/check is already running."
    if status == "different":
        return (
            "Sync done, but verification found differences: "
            f"{differ_count} changed, {missing_on_dst_count} missing on remote, "
            f"{missing_on_src_count} missing locally."
        )
    if status == "error":
        return (
            "Sync/check finished with errors: "
            f"{error_count} errors, {differ_count} changed, "
            f"{missing_on_dst_count} missing on remote, "
            f"{missing_on_src_count} missing locally."
        )
    return f"Rclone sync/check status: {status}."


def build_toast_html(
    status: str,
    match_count: int,
    missing_on_dst_count: int,
    missing_on_src_count: int,
    differ_count: int,
    error_count: int,
) -> str:
    title = html_escape(build_title(status))
    color = status_color(status)

    if status == "ok":
        body = f"Sync complete. All <b>{match_count}</b> checked files match."
    elif status == "busy":
        body = "Another sync/check is <b>already running</b>."
    elif status == "different":
        body = (
            "Sync complete, but verification found "
            f"<b>{differ_count}</b> changed, "
            f"<b>{missing_on_dst_count}</b> missing on remote, "
            f"<b>{missing_on_src_count}</b> missing locally."
        )
    elif status == "error":
        body = (
            f"<b>{error_count}</b> errors, "
            f"<b>{differ_count}</b> changed, "
            f"<b>{missing_on_dst_count}</b> missing on remote, "
            f"<b>{missing_on_src_count}</b> missing locally."
        )
    else:
        body = html_escape(f"Status: {status}")

    return f'<font color="{color}"><b>{title}</b></font><br>{body}'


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
) -> str:
    title = html_escape(build_title(status))
    color = status_color(status)

    parts = [
        f'<b><font color="{color}">{title}</font></b><br>',
        f"<b>Remote:</b> {html_escape(remote_path)}<br>",
        f"<b>Local:</b> {html_escape(local_dir)}<br>",
        f"<b>Summary:</b> {html_escape(build_text(status, match_count, missing_on_dst_count, missing_on_src_count, differ_count, error_count))}<br>",
        f"<b>Message:</b> {html_escape(message)}<br>",
        (
            "<b>Counts:</b> "
            f"matched={match_count}, "
            f"missing_on_remote={missing_on_dst_count}, "
            f"missing_locally={missing_on_src_count}, "
            f"changed={differ_count}, "
            f"errors={error_count}"
        ),
    ]

    def add_section(title_text: str, items: List[str], total_count: int) -> None:
        if total_count <= 0:
            return
        parts.append(f"<br><br><b>{html_escape(title_text)}</b><br>")
        parts.append("<br>".join(f"• {html_escape(item)}" for item in items))
        if total_count > max_paths:
            parts.append(f"<br>...and {total_count - max_paths} more")

    add_section("Missing On Remote", missing_on_dst_paths, missing_on_dst_count)
    add_section("Missing Locally", missing_on_src_paths, missing_on_src_count)
    add_section("Changed Files", differ_paths, differ_count)
    add_section("Errors", error_paths, error_count)

    return "".join(parts)


def build_autonotification_envelope(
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
) -> Dict[str, str]:
    title = build_title(status)
    text = build_text(
        status,
        match_count,
        missing_on_dst_count,
        missing_on_src_count,
        differ_count,
        error_count,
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
    )
    color = status_color(status)

    return generic.build_autonotification_envelope(
        notification_id=an_id,
        title=title,
        text=text,
        text_expanded=text_expanded,
        subtext=remote_path,
        ticker=title,
        status_bar_icon_manual=an_status_bar_icon,
        background_color=color,
        grouping=an_grouping,
        category_id=an_category_id,
        use_html=True,
    )
