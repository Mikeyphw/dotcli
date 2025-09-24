#!/data/data/com.termux/files/usr/bin/bash
# termux-run-command.sh
# Runs commands with sudo or tudo based on --superuser / -s flag.
# Usage:
#   ./termux-run-command.sh [-s|--superuser] &lt;command...&gt;
# If -s / --superuser is passed, runs command with sudo.
# Otherwise, runs command with tudo.

set -e

usage() {
  echo "Usage: $0 [-s|--superuser] &lt;command...&gt;"
  echo "  -s, --superuser    Run command with sudo"
  echo "  If flag not set, command runs with tudo"
  exit 1
}

# Parse flags
use_sudo=false
args=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    -s|--superuser)
      use_sudo=true
      shift
      ;;
    --)
      shift
      # All following positional args are commands
      while [[ $# -gt 0 ]]; do
        args+=("$1")
        shift
      done
      ;;
    -*)
      echo "Unknown option: $1"
      usage
      ;;
    *)
      args+=("$1")
      shift
      ;;
  esac
done

if [ ${#args[@]} -eq 0 ]; then
  echo "Error: No command provided."
  usage
fi

if $use_sudo; then
  sudo "${args[@]}"
else
  tudo "${args[@]}"
fi
