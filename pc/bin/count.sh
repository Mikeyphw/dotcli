#!/bin/bash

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
    [[ "$1" =~ ^[^:]+:[^:]+ ]]
}

# Parse arguments
if [[ $# -eq 0 ]]; then
    show_help
fi

# Get mandatory arguments
LOCATION="$1"
PATTERN="$2"
shift 2

# Check if using rclone
if is_remote "$LOCATION"; then
    if ! command -v rclone &> /dev/null; then
        echo "Error: rclone is not installed"
        exit 1
    fi
    USE_RCLONE=true
fi

# Process options
while [[ "$#" -gt 0 ]]; do
    case $1 in
        -r|--recursive) RECURSIVE=true ;;
        -v|--verbose) VERBOSE=true ;;
        -h|--help) show_help ;;
        -*)
            echo "Error: Unknown option $1"
            show_help
            exit 1
            ;;
        *)
            echo "Error: Too many arguments"
            show_help
            exit 1
            ;;
    esac
    shift
done

# Validate inputs
if [ -z "$LOCATION" ] || [ -z "$PATTERN" ]; then
    echo "Error: Both location and pattern must be specified"
    show_help
    exit 1
fi

if [ "$USE_RCLONE" = false ] && [ ! -d "$LOCATION" ]; then
    echo "Error: Local directory '$LOCATION' does not exist"
    exit 1
fi

# Process search
if [ "$USE_RCLONE" = true ]; then
    # Rclone remote processing
    RCLONE_CMD="$HOME/.local/bin/rclone ls \"$LOCATION\""
    
    if [ "$RECURSIVE" = false ]; then
        RCLONE_CMD+=" --max-depth 1"
    fi
    
    RCLONE_CMD+=" --include \"$PATTERN\""
    
    if [ "$VERBOSE" = true ]; then
        echo "Matching files in $LOCATION:"
        eval "$RCLONE_CMD"
        echo -e "\nTotal files: "
    fi
    
    COUNT=$(eval "$RCLONE_CMD | wc -l")
else
    # Local filesystem processing
    FIND_CMD="find \"$LOCATION\""
    if [ "$RECURSIVE" = false ]; then
        FIND_CMD+=" -maxdepth 1"
    fi
    FIND_CMD+=" -type f -name \"$PATTERN\""
    
    if [ "$VERBOSE" = true ]; then
        echo "Matching files in $LOCATION:"
        eval "$FIND_CMD -print"
        echo -e "\nTotal: "
    fi
    
    COUNT=$(eval "$FIND_CMD | wc -l")
fi

echo "$COUNT"

exit 0
