#!/usr/bin/env zsh
set -eu  # safer mode for zsh

########## Config ##########
CONFIG_FILE="$HOME/.config/folder-watcher/config.json"
BACKUPDIR="$HOME/.zsh-backup"
TMUX_SESSION="dir-watcher"

mkdir -p "$(dirname "$CONFIG_FILE")"
[[ -f "$CONFIG_FILE" ]] || print '{"folders":[]}' > "$CONFIG_FILE"

########## Helpers ##########
normalize_watchdir() {
    print -- "$1" | tr '/' '_'
}

folder_exists() {
    jq --arg wd "$1" '.folders[] | select(.watch_dir == $wd)' "$CONFIG_FILE" | grep -q .
}

add_folder() {
    local platform="$1" watch_dir="$2" remote_dir="$3"
    local do_backup="$4" backup_remote_dir="$5" name="$6" active="$7"

    if folder_exists "$watch_dir"; then
        print "❌ Folder $watch_dir already registered."
        return 1
    fi

    local tmpfile
    tmpfile=$(mktemp)
    if jq --arg platform "$platform" \
          --arg watch_dir "$watch_dir" \
          --arg remote_dir "$remote_dir" \
          --arg do_backup "$do_backup" \
          --arg backup_remote_dir "$backup_remote_dir" \
          --arg name "$name" \
          --argjson active "$active" \
        '.folders += [{
            platform: $platform,
            watch_dir: $watch_dir,
            remote_dir: $remote_dir,
            do_backup: $do_backup,
            backup_remote_dir: $backup_remote_dir,
            name: $name,
            active: $active
        }]' "$CONFIG_FILE" > "$tmpfile"; then
        print "✅ Folder \"$name\" registered successfully."
        mv "$tmpfile" "$CONFIG_FILE"
    else
        print "❌ Failed to update config. Check JSON validity or jq syntax."
        rm -f "$tmpfile"
        return 1
    fi
}

show_help() {
cat <<EOF
Usage: folder-watcher <mode> [options]

Modes:
  register    Register a new folder
  start       Start watcher in tmux
  stop        Stop watcher
  restart     Restart watcher
  status      Show watcher status
  list        List registered folders
  toggle      Toggle active/inactive folders
  logs        Tail logs for a folder

Options for 'register':
  -p <platform>         Platform name (required)
  -w <watch_dir>        Local directory to watch (required)
  -r <remote_dir>       Remote target directory (required)
  -d <yes|no>           Enable backup (optional, default: no)
  -b <backup_remote>    Backup target directory (optional)
  -n <name>             Custom folder name (optional)
  -h, --help            Show this help
EOF
}

list_folders() {
    jq -r '.folders[] | "\(.name)\tActive: \(.active)\tWatch: \(.watch_dir)"' "$CONFIG_FILE"
}

toggle_folders() {
    local -a folders
    folders=($(jq -r '.folders[].name' "$CONFIG_FILE"))
    for i in {1..$#folders}; do
        printf "%d) %s\n" "$i" "$folders[$i]"
    done
    print "Enter numbers to toggle:"; read -r selection
    local -a choices
    choices=("${(@s: :)selection}")
    for num in $choices; do
        local idx=$((num))
        if [[ -n "$folders[$idx]" ]]; then
            local tmp
            tmp=$(mktemp)
            jq --arg n "${folders[$idx]}" \
               '(.folders[] | select(.name==$n).active) |= (not)' \
               "$CONFIG_FILE" > "$tmp" && mv "$tmp" "$CONFIG_FILE"
        fi
    done
}

tail_logs() {
    local -a folders
    folders=($(jq -r '.folders[].name' "$CONFIG_FILE"))
    for i in {1..$#folders}; do
        printf "%d) %s\n" "$i" "$folders[$i]"
    done
    print "Enter folder number to tail:"; read -r num
    local idx=$((num))
    local name="${folders[$idx]}"
    local watchdir
    watchdir=$(jq -r --arg n "$name" '.folders[] | select(.name==$n).watch_dir' "$CONFIG_FILE")
    local normname=$(normalize_watchdir "$watchdir")
    tail -f "$TMPDIR/dir-watcher/folder-watcher-${normname}.log"
}

########## TMUX Control ##########
start_watcher() {
    local dotfiles_path="$HOME/.dotfiles"
    local script_path="$HOME/.dotfiles/common/bin/folder_watcher_loop.sh"

    # Use dotfiles-specific script if applicable
    if jq -e --arg wd "$dotfiles_path" '.folders[] | select(.watch_dir == $wd)' "$CONFIG_FILE" >/dev/null; then
        script_path="$HOME/.dotfiles/common/bin/folder_watcher_loop_dotfiles.sh"
    fi

    print "🚀 Starting watcher session '$TMUX_SESSION' with window 'watcher'..."

    tmux new-session -d -s "$TMUX_SESSION" -n watcher "zsh -c '
        export CONFIG_FILE=\"$CONFIG_FILE\"
        export SSH_AUTH_SOCK=\"$SSH_AUTH_SOCK\"
        export TMPPATH=\"\${TMPDIR:-/tmp}\"
        export USER=\"\$(whoami)\"
        export BATCH_INTERVAL=5
        export LOG_DIR=\"\$TMPPATH/dir-watcher\"
        export DOTFILES=\"$dotfiles_path\"
        mkdir -p \"\$LOG_DIR\"
        zsh \"$script_path\"
    '"
}




stop_watcher() {
    tmux kill-session -t "$TMUX_SESSION" 2>/dev/null || true
    print "🛑 Watcher session stopped"
}

status_watcher() {
    if tmux has-session -t "$TMUX_SESSION" 2>/dev/null; then
        print "Watcher running"
    else
        print "Watcher not running"
    fi
}

########## Option Parser Helper ##########
getopt_val() {
    local name="$1"
    eval "echo \${${name}[2]:-}"
}

########## Main ##########
if [[ $# -lt 1 ]]; then show_help; exit 0; fi
MODE="$1"; shift || true

case "$MODE" in
register)
    local PLATFORM=() WATCH_DIR=() REMOTE_DIR=() DO_BACKUP=() BACKUPREMOTEDIR=() NAME=() ACTIVE=true HELP=()
    zparseopts -D -E p:=PLATFORM w:=WATCH_DIR r:=REMOTE_DIR d:=DO_BACKUP b:=BACKUPREMOTEDIR n:=NAME h=HELP -help=HELP
    [[ -n "${HELP}" ]] && show_help && exit 0

    PLATFORM="$(getopt_val PLATFORM)"
    WATCH_DIR="$(getopt_val WATCH_DIR)"
    REMOTE_DIR="$(getopt_val REMOTE_DIR)"
    DO_BACKUP="${DO_BACKUP[2]:-no}"
    BACKUPREMOTEDIR="${BACKUPREMOTEDIR[2]:-}"
    NAME="${NAME[2]:-}"

    if [[ -z "$PLATFORM" || -z "$WATCH_DIR" || -z "$REMOTE_DIR" ]]; then
        print "❌ Error: -p, -w, -r are required."
        show_help
        exit 1
    fi

    [[ -z "$NAME" ]] && NAME="$(basename "$WATCH_DIR")"
    add_folder "$PLATFORM" "$WATCH_DIR" "$REMOTE_DIR" "$DO_BACKUP" "$BACKUPREMOTEDIR" "$NAME" "$ACTIVE"
    ;;
start) start_watcher ;;
stop) stop_watcher ;;
restart) stop_watcher; start_watcher ;;
status) status_watcher ;;
list) list_folders ;;
toggle) toggle_folders ;;
logs) tail_logs ;;
-h|--help) show_help ;;
*) print "Unknown mode: $MODE"; show_help; exit 1 ;;
esac
