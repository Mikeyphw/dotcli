#!/usr/bin/env python3
import argparse
import json
import os
import tempfile
from pathlib import Path

DEFAULT_DIR = Path("/storage/emulated/0/Pictures/.tmp")

def atomic_dump(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=4, ensure_ascii=False)
            handle.write("\n")
            handle.flush(); os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try: os.unlink(tmp_name)
        except FileNotFoundError: pass
        raise

def main() -> int:
    parser = argparse.ArgumentParser(description="Merge url_info*.json files atomically")
    parser.add_argument("--directory", type=Path, default=DEFAULT_DIR)
    parser.add_argument("--output", default="merged_url_info.json")
    args = parser.parse_args()
    directory = args.directory.expanduser()
    merged: dict = {}
    for path in sorted(directory.glob("url_info*.json")):
        if path.name == args.output:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"Error decoding JSON from file {path.name}: {exc}")
            return 1
        if not isinstance(data, dict):
            print(f"Error: {path.name} does not contain a JSON object")
            return 1
        merged.update(data)
    output = directory / args.output
    atomic_dump(output, merged)
    print(f"Merged JSON data has been written to {output}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
