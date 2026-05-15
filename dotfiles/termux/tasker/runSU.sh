#!/data/data/com.termux/files/usr/bin/bash

# run_with_sudo.sh
# This script receives a command as input (without sudo -c) and runs it wrapped inside sudo bash -c "command".
# Usage: ./run_with_sudo.sh your_command_here [arguments]
# Example: ./run_with_sudo.sh ls -la /root

# Check if at least one argument is provided
if [ "$#" -eq 0 ]; then
  echo "Usage: $0 command [arguments]"
  exit 1
fi

# Join all arguments into a single command string
COMMAND=""
for arg in "$@"; do
  # Properly escape each argument for safe execution
  COMMAND+="$(printf '%q ' "$arg")"
done

# Execute the command wrapped in sudo bash -c "<command>"
sudo bash -c "$COMMAND"
