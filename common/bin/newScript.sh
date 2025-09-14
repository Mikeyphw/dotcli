#!/usr/bin/env bash

# 🌐 Default values
DEFAULT_LOCATION="$HOME/.dotfiles/${HOSTNAME:-local}/bin"
DEFAULT_EDITOR="${EDITOR:-nano}"
DEFAULT_EXTENSION=""

# 📘 Help message
show_help() {
    echo "Usage: $(basename "$0") filename [-l location] [-e editor] [-s extension]"
    echo
    echo "Create a new script file and make it executable."
    echo
    echo "Parameters:"
    echo "  filename        Name of the script file (without extension unless specified)"
    echo
    echo "Options:"
    echo "  -l location     Target folder (default: $DEFAULT_LOCATION)"
    echo "  -e editor       Text editor to use (default: $DEFAULT_EDITOR)"
    echo "  -s extension    File extension (e.g. 'sh', 'py')"
    echo "  --help          Show this help message"
}

# 🧭 Handle --help
if [[ "$1" == "--help" || "$1" == "-h" ]]; then
    show_help
    exit 0
fi

# 🧱 Require filename
if [[ $# -lt 1 ]]; then
    echo "❌ Error: Filename is required."
    show_help
    exit 1
fi

# 📝 Get filename
SCRIPT_NAME="$1"
shift

# 🧩 Parse options
while getopts ":l:e:s:" opt; do
    case "$opt" in
        l) LOCATION="$OPTARG" ;;
        e) EDITOR="$OPTARG" ;;
        s) EXTENSION="$OPTARG" ;;
        \?) echo "❌ Invalid option: -$OPTARG"; show_help; exit 1 ;;
        :) echo "❌ Option -$OPTARG requires an argument."; show_help; exit 1 ;;
    esac
done

# 🧮 Apply defaults
LOCATION="${LOCATION:-$DEFAULT_LOCATION}"
EDITOR="${EDITOR:-$DEFAULT_EDITOR}"
EXTENSION="${EXTENSION:-$DEFAULT_EXTENSION}"

# 📁 Ensure directory exists
mkdir -p "$LOCATION"

# 🧠 Handle extensions
if [[ "$EXTENSION" == "py" ]]; then
    SCRIPT_NAME="${SCRIPT_NAME}.py"
    RUNNER_NAME="${SCRIPT_NAME%.py}.sh"
    echo "#!/usr/bin/env bash" > "$LOCATION/$RUNNER_NAME"
    echo "python3 \"$LOCATION/$SCRIPT_NAME\" \"\$@\"" >> "$LOCATION/$RUNNER_NAME"
    chmod +x "$LOCATION/$RUNNER_NAME"
elif [[ -n "$EXTENSION" ]]; then
    SCRIPT_NAME="${SCRIPT_NAME}.${EXTENSION}"
fi

# 📄 Create script file
SCRIPT_PATH="$LOCATION/$SCRIPT_NAME"
touch "$SCRIPT_PATH"

# 🐚 Add shebang for shell scripts
if [[ "$EXTENSION" == "sh" || -z "$EXTENSION" ]]; then
    echo "#!/usr/bin/env bash" >> "$SCRIPT_PATH"
fi

# 🔓 Make executable
chmod +x "$SCRIPT_PATH"

# ✍️ Open in editor
"$EDITOR" "$SCRIPT_PATH"

echo "✅ Script created at: $SCRIPT_PATH"

