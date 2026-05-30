#!/data/data/com.termux/files/usr/bin/env python3
# FILE: rclone_sync_autonotification_helper.py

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
            spec = importlib.util.spec_from_file_location(
                "autonotification_generic",
                candidate,
            )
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


def _copy_summary_text(copy_counts: Dict[str, int] | None, dry_run: bool) -> str:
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


def build_title(status: str) -> str:
    meta = _status_meta(status)
    return f"{meta['emoji']} {meta['label']}"


def build_text(
    status: str,
    match_count: int,
    missing_on_dst_count: int,
    missing_on_src_count: int,
    differ_count: int,
    error_count: int,
    copy_counts: Dict[str, int] | None = None,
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

    return f"{meta['tone']} {_summary_text(match_count, missing_on_dst_count, missing_on_src_count, differ_count, error_count)}"


def build_toast_text(
    status: str,
    match_count: int,
    missing_on_dst_count: int,
    missing_on_src_count: int,
    differ_count: int,
    error_count: int,
    copy_counts: Dict[str, int] | None = None,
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
    copy_counts: Dict[str, int] | None = None,
    dry_run: bool = False,
) -> str:
    title = html_escape("🧪 Dry run complete" if dry_run else build_title(status))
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
    copy_counts: Dict[str, int] | None = None,
    dry_run: bool = False,
) -> str:
    meta = _status_meta(status)
    title = html_escape("🧪 Dry run complete" if dry_run else build_title(status))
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
        parts.extend(
            [
                "<br><br>",
                f"<b>Details:</b><br>{html_escape(message)}",
            ]
        )

    _append_path_section(
        parts,
        "Missing from remote",
        "☁️",
        missing_on_dst_paths,
        missing_on_dst_count,
        max_paths,
    )
    _append_path_section(
        parts,
        "Missing from phone",
        "📱",
        missing_on_src_paths,
        missing_on_src_count,
        max_paths,
    )
    _append_path_section(
        parts,
        "Changed files",
        "🔁",
        differ_paths,
        differ_count,
        max_paths,
    )
    _append_path_section(
        parts,
        "Errors",
        "🚫",
        error_paths,
        error_count,
        max_paths,
    )

    parts.extend(
        [
            "<br><br>",
            f"<b>Next step:</b> {html_escape('Check the preview list before running without --dry-run.' if dry_run else meta['action'])}",
        ]
    )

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
    copy_counts: Dict[str, int] | None = None,
    dry_run: bool = False,
) -> Dict[str, str]:
    title = "🧪 Dry run complete" if dry_run else build_title(status)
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

    return generic.build_autonotification_envelope(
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
