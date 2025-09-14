#!/usr/bin/env bash

# 📁 File to store the last run timestamp
LAST_RUN_FILE="$HOME/.topgrade_last_run"

# ⏱️ Current timestamp
CURRENT_TIME=$(date +%s)

# 🏁 Flags
FORCE_RUN=false
QUIET_MODE=false

# 🧠 Parse flags
while [[ $# -gt 0 ]]; do
    case "$1" in
        --force) FORCE_RUN=true ;;
        --quiet) QUIET_MODE=true ;;
        --help|-h)
            echo "Usage: $(basename "$0") [--force] [--quiet]"
            echo "Runs topgrade only once per day unless --force is used."
            exit 0
            ;;
        *) echo "❌ Unknown option: $1"; exit 1 ;;
    esac
    shift
done

# 📅 Format timestamp to readable date (cross-platform)
format_date() {
    if date -d "@$1" &>/dev/null; then
        date -d "@$1" "+%Y-%m-%d %H:%M:%S"
    else
        date -u -r "$1" "+%Y-%m-%d %H:%M:%S"
    fi
}

# 🧮 Check last run
if [[ -f "$LAST_RUN_FILE" ]]; then
    LAST_RUN_TIME=$(cat "$LAST_RUN_FILE")

    # Get date strings for comparison
    if date -d "@$LAST_RUN_TIME" &>/dev/null; then
        LAST_RUN_DATE=$(date -d "@$LAST_RUN_TIME" "+%Y-%m-%d")
    else
        LAST_RUN_DATE=$(date -u -r "$LAST_RUN_TIME" "+%Y-%m-%d")
    fi
    CURRENT_DATE=$(date "+%Y-%m-%d")

    if [[ "$LAST_RUN_DATE" == "$CURRENT_DATE" && "$FORCE_RUN" == false ]]; then
        if [[ "$QUIET_MODE" == false ]]; then
            echo "⏳ Topgrade was last run on: $(format_date "$LAST_RUN_TIME")"
            echo "🛑 Already run today. Use --force to override."
        fi
        exit 0
    fi
else
    [[ "$QUIET_MODE" == false ]] && echo "📁 No previous run record found. Proceeding with topgrade..."
fi

# 🚀 Run topgrade
echo "🔧 Running topgrade..."
topgrade

# 📝 Save timestamp
echo "$CURRENT_TIME" > "$LAST_RUN_FILE"
echo "✅ Topgrade completed at: $(format_date "$CURRENT_TIME")"

