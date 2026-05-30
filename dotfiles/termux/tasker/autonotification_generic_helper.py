#!/data/data/com.termux/files/usr/bin/env python3

from __future__ import annotations

import time
from typing import Dict, Iterable, List, Sequence, Tuple


AN_SEPARATOR = "¦"

DEFAULT_FIELD_ORDER = [
    "id",
    "use_html",
    "title",
    "title_expanded",
    "text",
    "text_expanded",
    "subtext",
    "ticker",
    "status_bar_icon_manual",
    "background_color",
    "grouping",
    "category_id",
    "time",
]


def html_escape(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def now_epoch_ms() -> str:
    return f"{int(time.time())}000"


def join_fields(values: Sequence[str]) -> str:
    return AN_SEPARATOR.join(values)


def build_var_strings(
    items: Sequence[Tuple[str, str]],
) -> Dict[str, str]:
    return {
        "var_names": join_fields([name for name, _ in items]),
        "var_values": join_fields([value for _, value in items]),
    }


def build_autonotification_envelope(
    *,
    notification_id: str,
    title: str,
    text: str,
    text_expanded: str,
    subtext: str,
    ticker: str,
    status_bar_icon_manual: str,
    background_color: str,
    grouping: str,
    category_id: str,
    use_html: bool = True,
    title_expanded: str | None = None,
    when_ms: str | None = None,
    field_order: Sequence[str] | None = None,
    extra_fields: Iterable[Tuple[str, str]] | None = None,
) -> Dict[str, str]:
    values = {
        "id": notification_id,
        "use_html": "true" if use_html else "false",
        "title": title,
        "title_expanded": title if title_expanded is None else title_expanded,
        "text": text,
        "text_expanded": text_expanded,
        "subtext": subtext,
        "ticker": ticker,
        "status_bar_icon_manual": status_bar_icon_manual,
        "background_color": background_color,
        "grouping": grouping,
        "category_id": category_id,
        "time": now_epoch_ms() if when_ms is None else when_ms,
    }

    order = list(DEFAULT_FIELD_ORDER if field_order is None else field_order)

    if extra_fields:
        for name, value in extra_fields:
            values[name] = value
            if name not in order:
                order.append(name)

    items = [(name, str(values.get(name, ""))) for name in order]
    return build_var_strings(items)
