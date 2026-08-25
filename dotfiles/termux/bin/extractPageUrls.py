#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

DEFAULT_INPUT = Path("/storage/emulated/0/Pictures/.tmp/currentPage.json")
DEFAULT_OUTPUT = Path("/storage/emulated/0/Pictures/.tmp/url_info.json")


def atomic_dump(path: Path, data: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=4, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass
        raise


def load_json_object(path: Path, *, missing_ok: bool = False) -> dict[str, Any]:
    if not path.exists():
        if missing_ok:
            return {}
        raise ValueError(f"JSON input does not exist: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid JSON in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return data


def validate_existing_entries(data: dict[str, Any], path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for key, value in data.items():
        if not isinstance(key, str) or not isinstance(value, str):
            raise ValueError(f"Existing URL state must map strings to strings: {path}")
        result[key] = value
    return result


def extract_entries(input_data: dict[str, Any], pattern: re.Pattern[str], ignore_link_flair: bool) -> dict[str, str]:
    data = input_data.get("data")
    if not isinstance(data, dict):
        raise ValueError("Input JSON field 'data' must be an object")
    children = data.get("children")
    if not isinstance(children, list):
        raise ValueError("Input JSON field 'data.children' must be a list")

    entries: dict[str, str] = {}
    for index, child in enumerate(children):
        if not isinstance(child, dict) or not isinstance(child.get("data"), dict):
            raise ValueError(f"Input child {index} must contain an object field 'data'")
        item = child["data"]
        flair = item.get("link_flair_text")
        url = item.get("url_overridden_by_dest")
        title = item.get("title")
        if url is None or title is None:
            continue
        if not isinstance(url, str) or not isinstance(title, str):
            raise ValueError(f"Input child {index} URL/title must be strings")
        if not (url.startswith("https://i.redd.it") or "/gallery/" in url):
            continue
        if ignore_link_flair or (isinstance(flair, str) and pattern.search(flair)):
            # json.loads already decoded Unicode; never re-encode through unicode_escape.
            entries[url] = title
    return entries


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Filter Reddit page JSON into URL/title state")
    parser.add_argument("regex_pattern")
    parser.add_argument("ignore_link_flair", nargs="?", default="false")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        pattern = re.compile(args.regex_pattern)
    except re.error as exc:
        print(f"Invalid regex pattern: {exc}")
        return 2
    raw_flag = str(args.ignore_link_flair).casefold()
    if raw_flag not in {"true", "false"}:
        print("ignore_link_flair must be 'true' or 'false'")
        return 2
    try:
        existing = validate_existing_entries(load_json_object(args.output, missing_ok=True), args.output)
        input_data = load_json_object(args.input)
        new_entries = extract_entries(input_data, pattern, raw_flag == "true")
        merged = dict(existing)
        merged.update(new_entries)
        if merged:
            atomic_dump(args.output, merged)
            print(f"Updated output file: {args.output}")
        else:
            print("No valid entries found to write.")
    except ValueError as exc:
        # Fail before publication; malformed existing state is never replaced with defaults.
        print(f"Error: {exc}")
        return 1
    except OSError as exc:
        print(f"Error writing output file: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
