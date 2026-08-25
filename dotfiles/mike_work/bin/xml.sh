#!/usr/bin/env bash
set -euo pipefail
command -v editx.py >/dev/null || { echo "managed editx.py not found in PATH" >&2; exit 127; }
exec python3 "$(command -v editx.py)" "$@"
