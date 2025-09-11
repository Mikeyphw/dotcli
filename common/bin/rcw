#!/bin/bash

# Paths
TERABOX_RCLONE="$HOME/.local/bin/rclone"
SYSTEM_RCLONE="rclone"
LOG_FILE="$HOME/rclone_wrapper.log"

# Command categories
NEEDS_PROGRESS=("copy" "sync" "move" "copyto" "moveto")
UPLOAD_COMMANDS=("copy" "sync" "move" "copyto" "moveto")
DESTRUCTIVE_COMMANDS=("delete" "purge")

# Remotes that require Terabox binary
TERABOX_REMOTES=("Terabox" "All")

# Flags
NO_DEFAULT_FLAGS=false
NO_PROGRESS=false
DRY_RUN=false
VERBOSE=false
PREVIEW=false
SIMULATE=false
CRON_MODE=false
AUTO_CONFIRM=false
NOTIFY=false

# Notification function
send_notification() {
    if [ "$NOTIFY" = false ]; then return 0; fi
    local title="$1"
    local message="$2"
    if command -v termux-notification >/dev/null 2>&1; then
        termux-notification -t "$title" -c "$message"
    elif command -v notify-send >/dev/null 2>&1; then
        notify-send "$title" "$message"
    else
        [ "$VERBOSE" = true ] && echo "Notification: $title - $message"
    fi
}

# Expand environment variables safely
expand_env_vars() {
    local input="$1"
    local expanded
    expanded=$(eval "echo \"${input}\"")
    echo "$expanded"
}

# Parse command
if [ "$#" -lt 1 ]; then
    echo -e "\033[1;31mUsage:\033[0m $0 <rclone-command> [options]"
    echo "Options:"
    echo "  --no-default-flags    Disable default flags"
    echo "  --no-progress         Suppress progress output"
    echo "  --dry-run-wrapper     Enable rclone's dry-run mode"
    echo "  --verbose, -v         Enable verbose output"
    echo "  --preview             Show the command that would be run"
    echo "  --simulate            Simulate command execution"
    echo "  --cron                Run in cron mode (no interactive prompts)"
    echo "  -y, --yes             Auto-confirm prompts"
    echo "  --notify              Enable notifications"
    exit 1
fi

COMMAND=$1
shift

# Parse arguments
ARGS=()
for arg in "$@"; do
    case "$arg" in
        --no-default-flags) NO_DEFAULT_FLAGS=true ;;
        --no-progress) NO_PROGRESS=true ;;
        --dry-run-wrapper) DRY_RUN=true ;;
        --verbose|-v) VERBOSE=true ;;
        --preview) PREVIEW=true ;;
        --simulate) SIMULATE=true ;;
        --cron) CRON_MODE=true ;;
        -y|--yes) AUTO_CONFIRM=true ;;
        --notify) NOTIFY=true ;;
        *) ARGS+=("$(expand_env_vars "$arg")") ;;
    esac
done

# Detect if any remote matches Terabox list
IS_TERABOX=false
IS_UPLOAD=false
IS_DOWNLOAD=false

for ((i=0; i<${#ARGS[@]}; i++)); do
    for remote in "${TERABOX_REMOTES[@]}"; do
        if [[ "${ARGS[$i]}" == "$remote:"* ]]; then
            IS_TERABOX=true
            [ $i -eq 0 ] && IS_DOWNLOAD=true
            [ $i -eq 1 ] && IS_UPLOAD=true
            break 2
        fi
    done
done

# Select binary
RCLONE_BIN="$SYSTEM_RCLONE"
if [ "$IS_TERABOX" = true ]; then
    RCLONE_BIN="$TERABOX_RCLONE"
    [ "$VERBOSE" = true ] && echo -e "\033[1;34mUsing Terabox-specific rclone binary\033[0m"
fi

# Build command
CMD_ARRAY=("$RCLONE_BIN" "$COMMAND")

# Add default flags unless disabled
if [ "$NO_DEFAULT_FLAGS" = false ]; then
    if [[ " ${NEEDS_PROGRESS[@]} " =~ " ${COMMAND} " && "$NO_PROGRESS" = false ]]; then
        CMD_ARRAY+=("--progress")
    fi

    if [[ " ${UPLOAD_COMMANDS[@]} " =~ " ${COMMAND} " ]]; then
        if [[ "$IS_UPLOAD" = true && "$IS_TERABOX" = true ]]; then
            CMD_ARRAY+=("--terabox-upload-threads" "3")
        elif [[ "$IS_DOWNLOAD" = true && "$IS_TERABOX" = true ]]; then
            CMD_ARRAY+=("--multi-thread-streams" "1")
        else
            CMD_ARRAY+=("--transfers" "6")
        fi
    fi
fi

# Add optional flags
$DRY_RUN && CMD_ARRAY+=("--dry-run")
$VERBOSE && CMD_ARRAY+=("-vv")

# Add remaining arguments
CMD_ARRAY+=("${ARGS[@]}")

# Interactive confirmation for destructive commands
if [[ " ${DESTRUCTIVE_COMMANDS[@]} " =~ " ${COMMAND} " && "$CRON_MODE" = false && "$AUTO_CONFIRM" = false ]]; then
    [ "$VERBOSE" = true ] && echo -e "\033[1;33mWarning:\033[0m This will permanently delete data. Continue? [y/N]"
    read -r CONFIRM
    [[ "$CONFIRM" != "y" && "$CONFIRM" != "Y" ]] && [ "$VERBOSE" = true ] && echo "Aborted." && exit 1
fi

# Preview mode
if [ "$PREVIEW" = true ]; then
    echo -e "\033[1;36mPreview:\033[0m ${CMD_ARRAY[@]}"
    exit 0
fi

# Simulate mode
if [ "$SIMULATE" = true ]; then
    echo -e "\033[1;32mSimulating:\033[0m ${CMD_ARRAY[@]}"
    echo "Pretending to run command..."
    exit 0
fi

# Execute and log
[ "$VERBOSE" = true ] && echo -e "\033[1;32mExecuting:\033[0m ${CMD_ARRAY[@]}"
script -q -c "$(printf '%q ' "${CMD_ARRAY[@]}")" "$LOG_FILE"
EXIT_CODE=${PIPESTATUS[0]}

# Exit status + notification
if [ $EXIT_CODE -eq 0 ]; then
    [ "$VERBOSE" = true ] && echo -e "\033[1;32mSuccess.\033[0m"
    send_notification "Rclone Wrapper" "✅ Success: $COMMAND completed."
else
    [ "$VERBOSE" = true ] && echo -e "\033[1;31mError: Command failed with exit code $EXIT_CODE\033[0m"
    send_notification "Rclone Wrapper" "❌ Error: $COMMAND failed with exit code $EXIT_CODE."
fi

exit $EXIT_CODE
