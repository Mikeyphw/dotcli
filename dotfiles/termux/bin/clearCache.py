#!/usr/bin/env python3
"""Compatibility source for the retired Termux clearCache implementation.

The enabled manifest entry uses termux/tasker/clearCache.py.  Running this
repository copy delegates to that hardened implementation; an installed orphan
copy fails closed rather than performing the legacy best-effort cleanup.
"""
from pathlib import Path
import runpy

canonical = Path(__file__).resolve().parents[1] / "tasker" / "clearCache.py"
if not canonical.is_file():
    raise SystemExit("canonical clearCache.py is unavailable; refusing legacy cleanup")
runpy.run_path(str(canonical), run_name="__main__")
