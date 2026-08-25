#!/usr/bin/env bash
set -euo pipefail
command -v modSwitch.py >/dev/null || { echo "managed modSwitch.py not found in PATH" >&2; exit 127; }
exec python3 "$(command -v modSwitch.py)" "$@"
