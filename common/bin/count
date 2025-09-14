#!/usr/bin/env bash

# Defaults
RECURSIVE=false
VERBOSE=false
USE_RCLONE=false

show_help() {
    echo "Usage: $(basename "$0") <directory|remote> <pattern> [options]"
    echo "Count files matching a pattern in local directory or rclone remote"
    echo ""
    echo "Arguments:"
    echo "  directory    Local directory or rclone remote (e.g., 'remote:path')"
    echo "  pattern      File pattern to match (e.g., \"*.txt\")"
    echo ""
    echo "Options:"
    echo "  -r, --recursive      Search recursively in subdirectories"
    echo "  -v, --verbose        Show matching files (default: only show count)"
    echo "  -h, --help           Show this help message"
    echo ""
    echo "Examples:"
    echo "  Local directory: ./countfiles.sh /path/to/files \"*.txt\" -v"
    echo "  Rclone remote:   ./countfiles.sh gdrive:backups \"*.zip\" -r"
    exit 0
}

# Check if path is an rclone remote
is_remote() {
    [[ "$1" =~ ^[^:]+:.+ ]]
}

# Parse arguments
if [[ $# -lt 2 ]]; then
    show_help
fi

LOCATION="$1"
PATTERN="$2"
shift 2

# Detect rclone usage
if is_remote "$LOCATION"; then
    USE_RCLONE=true
fi

# Parse options
while [[ $# -gt 0 ]]; do
    case "$1" in
        -r|--recursive) RECURSIVE=true ;;
        -v|--verbose) VERBOSE=true ;;
        -h|--help) show_help ;;
        -*)
            echo "❌ Error: Unknown option '$1'"
            show_help
            ;;
        *)
            echo "❌ Error: Unexpected argument '$1'"
            show_help
            ;;
    esac
    shift
done

# Validate local directory
if [[ "$USE_RCLONE" == false && ! -d "$LOCATION" ]]; then
    echo "❌ Error: Local directory '$LOCATION' does not exist"
    exit 1
fi

# Search logic
if [[ "$USE_RCLONE" == true ]]; then
    # Rclone remote
    RCLONE_BIN="${RCLONE_BIN:-rclone}"  # fallback to system rclone
    CMD=("$RCLONE_BIN" ls "$LOCATION")

    [[ "$RECURSIVE" == false ]] && CMD+=("--max-depth" "1")
    CMD+=("--include" "$PATTERN")

    if [[ "$VERBOSE" == true ]]; then
        echo "📁 Matching files in remote '$LOCATION':"
        "${CMD[@]}"
        echo -e "\n📊 Total files:"
    fi

    COUNT=$("${CMD[@]}" | wc -l)
else
    # Local filesystem
    CMD=(find "$LOCATION")
    [[ "$RECURSIVE" == false ]] && CMD+=("-maxdepth" "1")
    CMD+=("-type" "f" -name "$PATTERN")

    if [[ "$VERBOSE" == true ]]; then
        echo "📁 Matching files in '$LOCATION':"
        "${CMD[@]}"
        echo -e "\n📊 Total files:"
    fi

    COUNT=$("${CMD[@]}" | wc -l)
fi

echo "$COUNT"
exit 0
