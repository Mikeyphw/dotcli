#!/bin/bash

# Default values
DEVICE_IP="192.168.15.20"
MAX_WAIT=6900
METHOD=""
MOUNT_POINT="/mnt/device_scripts"
TARGET_DIR="/sdcard/Documents/Scripts"
TMPDIR="${TMPDIR:-/tmp}"

# Parse optional flags
while [[ "$1" == --* ]]; do
  case "$1" in
    --ip)
      DEVICE_IP="$2"
      shift 2
      ;;
    --timeout)
      MAX_WAIT="$2"
      shift 2
      ;;
    --method)
      METHOD="$2"
      if [[ ! "$METHOD" =~ ^(ssh|gvs|adb)$ ]]; then
        echo "❌ Invalid method: $METHOD. Must be one of ssh, gvs, adb."
        exit 1
      fi
      shift 2
      ;;
    --mount)
      MOUNT_POINT="$2"
      shift 2
      ;;
    *)
      echo "❌ Unknown option: $1"
      exit 1
      ;;
  esac
done

# Remaining argument: command or local script path
CMD="$1"

if [ -z "$CMD" ]; then
  echo "⚠️ Usage: $0 [--ip <device_ip>] [--timeout <seconds>] [--method <ssh|gvs|adb>] [--mount <path>] '<command_or_script_path>'"
  exit 1
fi

# Generate epoch timestamp in milliseconds
EPOCH_MS=$(($(date +%s%N)/1000000))

# Prepare .run file
if [ -f "$CMD" ]; then
  SCRIPT_BASENAME="$(basename "$CMD")"
  SCRIPT_NAME="${SCRIPT_BASENAME%.*}"
  RUN_FILE="${TMPDIR}/${EPOCH_MS}-${SCRIPT_NAME}.run"
  cp "$CMD" "$RUN_FILE"
else
  CMD=$(echo "$CMD" | sed -E 's/^sudo[[:space:]]+//')
  SCRIPT_NAME="$(echo "$CMD" | awk '{print $1}' | sed 's/[^a-zA-Z0-9._-]//g')"
  RUN_FILE="${TMPDIR}/${EPOCH_MS}-${SCRIPT_NAME}.run"
  echo "$CMD" > "$RUN_FILE"
fi

OUTPUT_FILE="${EPOCH_MS}-${SCRIPT_NAME}.json"
LOCAL_OUTPUT="${TMPDIR}/output_${OUTPUT_FILE}"

# Function: Try GVS
try_gvs() {
  cp "$RUN_FILE" "$MOUNT_POINT/scripts/" 2>/dev/null || return 1
  echo "✅ Trigger sent via GVS"
  for ((i=1; i<=MAX_WAIT; i++)); do
    sleep 1
    if [ -f "$MOUNT_POINT/scripts/outputs/$OUTPUT_FILE" ]; then
      cp "$MOUNT_POINT/scripts/outputs/$OUTPUT_FILE" "$LOCAL_OUTPUT" 2>/dev/null || return 1
      return 0
    fi
  done
  return 1
}

# Function: Try SSH
try_ssh() {
  ssh -p 8022 "$DEVICE_IP" "mkdir -p $TARGET_DIR/outputs" >/dev/null 2>&1 || return 1
  scp -P 8022 "$RUN_FILE" "$DEVICE_IP:$TARGET_DIR/" >/dev/null 2>&1 || return 1
  echo "✅ Trigger sent via SSH"
  for ((i=1; i<=MAX_WAIT; i++)); do
    sleep 1
    ssh -p 8022 "$DEVICE_IP" "ls $TARGET_DIR/outputs/$OUTPUT_FILE" >/dev/null 2>&1 && {
      scp -P 8022 "$DEVICE_IP:$TARGET_DIR/outputs/$OUTPUT_FILE" "$LOCAL_OUTPUT" >/dev/null 2>&1 || return 1
      return 0
    }
  done
  return 1
}

# Function: Try ADB
try_adb() {
  adb connect "${DEVICE_IP}:5555" >/dev/null 2>&1 || return 1
  adb -s "${DEVICE_IP}:5555" push "$RUN_FILE" "$TARGET_DIR/" >/dev/null 2>&1 || return 1
  echo "✅ Trigger sent via ADB"
  for ((i=1; i<=MAX_WAIT; i++)); do
    sleep 1
    adb -s "${DEVICE_IP}:5555" shell ls "$TARGET_DIR/outputs/$OUTPUT_FILE" >/dev/null 2>&1 && {
      adb -s "${DEVICE_IP}:5555" pull "$TARGET_DIR/outputs/$OUTPUT_FILE" "$LOCAL_OUTPUT" >/dev/null 2>&1 || return 1
      return 0
    }
  done
  return 1
}

# Select method
SUCCESS=1
case "$METHOD" in
  gvs) try_gvs && SUCCESS=0 ;;
  ssh) try_ssh && SUCCESS=0 ;;
  adb) try_adb && SUCCESS=0 ;;
  "")
    try_gvs && SUCCESS=0 || \
    try_ssh && SUCCESS=0 || \
    try_adb && SUCCESS=0
    ;;
esac

# Handle result
if [ "$SUCCESS" -eq 0 ]; then
  if ! jq empty "$LOCAL_OUTPUT" 2>/dev/null; then
    echo "❌ Output file is not valid JSON"
    rm -f "$RUN_FILE" "$LOCAL_OUTPUT"
    exit 1
  fi

  STDOUT=$(jq -r '.stdout // empty' "$LOCAL_OUTPUT")
  STDERR=$(jq -r '.stderr // empty' "$LOCAL_OUTPUT")
  EXIT_CODE=$(jq -r '.exit // 1' "$LOCAL_OUTPUT")

  [ -n "$STDOUT" ] && echo "$STDOUT"
  [ -n "$STDERR" ] && echo "$STDERR" >&2

  rm -f "$RUN_FILE" "$LOCAL_OUTPUT"
  exit "$EXIT_CODE"
else
  echo "⏱️ Timed out or failed using all methods"
  rm -f "$RUN_FILE" "$LOCAL_OUTPUT"
  exit 1
fi
