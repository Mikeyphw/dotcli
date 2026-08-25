#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

T_HOME="${HOME:-/data/data/com.termux/files/home}"
TARGET_BIN="${RCLONE_TARGET:-$T_HOME/.local/bin/rclone}"
URL="${RCLONE_GIT_URL:-https://github.com/x1arch/rclone.git}"
BRANCH="${RCLONE_GIT_BRANCH:-backend/terabox}"
mkdir -p "$(dirname "$TARGET_BIN")"
work="$(mktemp -d "${TMPDIR:-$T_HOME}/rclone-build.XXXXXX")"
trap 'rm -rf "$work"' EXIT INT TERM

echo "Cloning rclone into staging..."
git clone --depth 1 --branch "$BRANCH" "$URL" "$work/rclone"

echo "Building rclone..."
make -C "$work/rclone"
[[ -x "$work/rclone/rclone" ]] || { echo "Build did not produce executable rclone" >&2; exit 1; }
"$work/rclone/rclone" --version >/dev/null

stage="$(mktemp "$(dirname "$TARGET_BIN")/.rclone.XXXXXX")"
cp "$work/rclone/rclone" "$stage"
chmod 0755 "$stage"
"$stage" --version >/dev/null
mv -f -- "$stage" "$TARGET_BIN"

echo "Successfully installed rclone"
"$TARGET_BIN" --version
