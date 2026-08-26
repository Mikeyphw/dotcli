#!/usr/bin/env python3
"""Compatibility entrypoint for the canonical Tasker cache cleaner."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def main() -> None:
    target = Path(__file__).resolve().parent.parent / "tasker" / "clearCache.py"
    if not target.is_file():
        raise SystemExit(f"canonical clearCache.py is missing: {target}")
    os.execv(sys.executable, [sys.executable, str(target), *sys.argv[1:]])


if __name__ == "__main__":
    main()
