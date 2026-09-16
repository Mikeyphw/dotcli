#!/usr/bin/env bash
set -euo pipefail
command -v aoe3_civ.py >/dev/null || { echo "managed aoe3_civ.py not found in PATH" >&2; exit 127; }
exec python3 "$(command -v aoe3_civ.py)" "$@"
