#!/usr/bin/env bash
set -euo pipefail
command -v update_system.py >/dev/null || { echo "managed update_system.py not found in PATH" >&2; exit 127; }
exec python3 "$(command -v update_system.py)" "$@"
