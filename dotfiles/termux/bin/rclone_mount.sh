#!/data/data/com.termux/files/usr/bin/bash

# Check if remote parameter is provided
if [ -z "$1" ]; then
    echo "Error: Please provide the remote name as a parameter"
    echo "Usage: $0 <remote> [--umount|-u]"
    exit 1
fi

REMOTE=$1
RCLONE_CONF="${RCLONE_CONFIG:-$HOME/.config/rclone/rclone.conf}"
RCLONE_BIN="${RCLONE_BIN:-$(command -v rclone || true)}"
[ -n "$RCLONE_BIN" ] || { echo "rclone not found in PATH" >&2; exit 127; }
CLOUD_DIR="/mnt/Cloud/$REMOTE"
MOUNT_POINTS=(
    "/mnt/runtime/full/emulated/0/$REMOTE"
    "/mnt/runtime/default/emulated/0/$REMOTE"
    "/mnt/runtime/read/emulated/0/$REMOTE"
    "/mnt/runtime/write/emulated/0/$REMOTE"
)

# Function to execute commands with su -M -c (for bind mounts specifically)
su_mount() {
    su -M -c "$1" 2>/dev/null
}

# Function to check if remote exists in config using sudo
check_remote_exists() {
    echo "Checking if remote '$REMOTE' exists in rclone config..."
    local remotes
    if ! remotes="$(timeout 10 "$RCLONE_BIN" listremotes --config "$RCLONE_CONF")"; then
        echo "Error: could not read rclone remotes" >&2
        exit 1
    fi
    if ! grep -Fxq "$REMOTE:" <<<"$remotes"; then
        echo "Error: Remote '$REMOTE' not found in rclone config" >&2
        printf '%s\n' "$remotes" >&2
        exit 1
    fi
    if ! timeout 20 "$RCLONE_BIN" lsd "$REMOTE:" --max-depth 1 --config "$RCLONE_CONF" >/dev/null; then
        echo "Error: Remote '$REMOTE' is configured but unavailable" >&2
        exit 1
    fi
}

# Function to unmount all mount points
unmount_mount_points() {
    echo "Unmounting $REMOTE..."
    
    # Unmount bind mounts using su -M -c
    for MOUNT_POINT in "${MOUNT_POINTS[@]}"; do
        su_mount "umount \"$MOUNT_POINT\"" && echo "Unmounted $MOUNT_POINT" || echo "$MOUNT_POINT not mounted"
    done

    # Unmount main directory using sudo
    sudo umount "$CLOUD_DIR" 2>/dev/null && echo "Unmounted $CLOUD_DIR" || echo "$CLOUD_DIR not mounted"
    
    # Clean up empty directories
    for MOUNT_POINT in "${MOUNT_POINTS[@]}"; do
        if [ -d "$MOUNT_POINT" ]; then
            su_mount "rmdir \"$MOUNT_POINT\"" && echo "Removed directory $MOUNT_POINT" || echo "Could not remove $MOUNT_POINT (not empty)"
        fi
    done
    
    if [ -d "$CLOUD_DIR" ]; then
        sudo rmdir "$CLOUD_DIR" 2>/dev/null && echo "Removed directory $CLOUD_DIR" || echo "Could not remove $CLOUD_DIR (not empty)"
    fi
    
    echo "Unmount operations completed for remote: $REMOTE"
    exit 0
}

# Check for unmount flag
if [ "$2" = "--umount" ] || [ "$2" = "-u" ]; then
    unmount_mount_points
fi

# Verify remote exists before proceeding
check_remote_exists

# Create Cloud directory if it doesn't exist
if [ ! -d "$CLOUD_DIR" ]; then
    echo "Creating Cloud directory: $CLOUD_DIR"
    sudo mkdir -p "$CLOUD_DIR"
    sudo chmod 777 "$CLOUD_DIR"
fi

# Mount the remote using rclone with sudo
echo "Mounting remote $REMOTE to $CLOUD_DIR"
su -M -c "/data/data/com.termux/files/usr/bin/sudo '$RCLONE_BIN' mount '$REMOTE': '$CLOUD_DIR' --config '$RCLONE_CONF' --allow-other \
     --user-agent=1000 \
     --dir-cache-time 1000h \
     --poll-interval 15s \
     --umask 000 \
     --cache-dir=/storage/emulated/0/.cache \
     --drive-acknowledge-abuse \
     --vfs-cache-mode full \
     --vfs-cache-max-size 5G \
     --vfs-cache-max-age 1h \
     --drive-chunk-size 128M \
     --log-file /storage/emulated/0/.logs/rclone_mount.log \
     --buffer-size 256M \
     --log-level INFO &" 
# Wait a moment for the mount to complete
sleep 3

# Create mount points and bind mount using su -M -c
for MOUNT_POINT in "${MOUNT_POINTS[@]}"; do
    if [ ! -d "$MOUNT_POINT" ]; then
        echo "Creating mount point: $MOUNT_POINT"
        su_mount "mkdir -p \"$MOUNT_POINT\""
        su_mount "chmod 777 \"$MOUNT_POINT\""
    fi
    
    echo "Binding $CLOUD_DIR to $MOUNT_POINT"
    su_mount "mount --bind \"$CLOUD_DIR\" \"$MOUNT_POINT\""
done

echo "Mount operations completed for remote: $REMOTE"
echo "To unmount later, run: $0 $REMOTE --umount" 
