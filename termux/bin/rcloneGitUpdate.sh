#!/data/data/com.termux/files/usr/bin/bash

# Script: update-and-install-rclone.sh
T_HOME="/data/data/com.termux/files/home"
REPO_DIR="$T_HOME/rclone"
TARGET_BIN="$T_HOME/.local/bin/rclone"
URL="https://github.com/x1arch/rclone.git"

sudo rm -rf $T_HOME/go
sudo rm -rf $T_HOME/rclone
cd $T_HOME && git clone --branch "backend/terabox" $URL && cd $REPO_DIR

# Build rclone
echo "Building rclone..."
if ! make; then
    echo "Build failed" >&2
    exit 1
fi

# Ensure target directory exists
mkdir -p "$(dirname "$TARGET_BIN")"

# Install binary
echo "Installing rclone to $TARGET_BIN..."
if ! mv -f rclone "$TARGET_BIN"; then
    echo "Failed to install binary" >&2
    exit 1
fi

# Verify installation
if [ -x "$TARGET_BIN" ]; then
    echo "Successfully installed rclone"
    "$TARGET_BIN" --version
else
    echo "Installation verification failed" >&2
    exit 1
fi
