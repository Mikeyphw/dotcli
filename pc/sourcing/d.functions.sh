ya() {
  if [[ "$1" == "pack" ]]; then
    shift
    command ya pkg "$@"
  else
    command ya "$@"
  fi
}

chroot_manjaro_auto() {
    local vdi_path="$HOMEII/VirtualBox VMs/PopOS/PopOS.vdi"
    local device="/dev/nbd0"
    local partition="${device}p1"
    local mount_point="/mnt/manjaro"
    local start_vnc=false
    local login_as_root=false
    local chroot_user="mike"

    # Parse flags
    for arg in "$@"; do
        case "$arg" in
            --vnc) start_vnc=true ;;
            --root) login_as_root=true ;;
        esac
    done

    if $login_as_root; then
        chroot_user="root"
    fi

    echo "🔌 Loading nbd kernel module..."
    if ! sudo modprobe nbd max_part=8; then
        echo "❌ Failed to load nbd kernel module."
        return 1
    fi

    echo "🔗 Connecting VDI to $device..."
    if ! sudo qemu-nbd --connect="$device" "$vdi_path"; then
        echo "❌ Failed to connect VDI to $device."
        return 1
    fi

    echo "📦 Mounting Btrfs subvolume '@'..."
    sudo mkdir -p "$mount_point"
    if ! sudo mount -o subvol=@ "$partition" "$mount_point"; then
        echo "❌ Failed to mount subvolume '@'. Trying base mount for inspection..."
        if ! sudo mount "$partition" "$mount_point"; then
            echo "❌ Failed to mount partition $partition."
            sudo qemu-nbd --disconnect "$device"
            return 1
        fi
        echo "📋 Subvolumes available:"
        sudo btrfs subvolume list "$mount_point"
        echo "🛑 Aborting. Please verify subvolume names and rerun."
        sudo umount "$mount_point"
        sudo qemu-nbd --disconnect "$device"
        return 1
    fi

    echo "📁 Mounting subvolume '@home'..."
    sudo mkdir -p "$mount_point/home"
    if ! sudo mount -o subvol=@home "$partition" "$mount_point/home"; then
        echo "⚠️ Failed to mount '@home' subvolume. Continuing without it."
    fi

    echo "🔧 Binding system directories..."
    local sys_dirs=(dev proc sys run dev/pts dev/shm)
    for dir in "${sys_dirs[@]}"; do
        if [ -d "/$dir" ]; then
            sudo mount --rbind "/$dir" "$mount_point/$dir"
            sudo mount --make-rslave "$mount_point/$dir"
        else
            echo "⚠️ Host directory /$dir does not exist, skipping bind mount."
        fi
    done

    echo "🚪 Entering chroot as '$chroot_user'..."
    if $start_vnc; then
        sudo chroot "$mount_point" /bin/bash -c "vncserver :1 && su - $chroot_user"
    else
        sudo chroot "$mount_point" /bin/su - "$chroot_user"
    fi

    echo "🚿 Cleaning up after chroot..."

    echo "🧨 Killing processes using $mount_point..."
    sudo fuser -km "$mount_point" || echo "⚠️ No active processes found or already killed."

    local unmount_dirs=(home dev/pts dev/shm run sys proc dev)
    for dir in "${unmount_dirs[@]}"; do
        local target="$mount_point/$dir"
        if mountpoint -q "$target"; then
            echo "Unmounting $target"
            if ! sudo umount -l "$target"; then
                echo "⚠️ Failed to unmount $target"
            fi
        fi
    done

    if mountpoint -q "$mount_point"; then
        echo "Unmounting $mount_point"
        if ! sudo umount -l "$mount_point"; then
            echo "⚠️ Failed to unmount $mount_point"
        fi
    fi

    echo "🔌 Disconnecting NBD device..."
    if ! sudo qemu-nbd --disconnect "$device"; then
        echo "⚠️ Failed to disconnect $device"
    fi

    # Verify /dev/pts is still mounted on the host and remount if missing
    if ! mount | grep -q '/dev/pts'; then
        echo "⚠️ /dev/pts is not mounted on the host. Remounting..."
        if sudo mount -t devpts devpts /dev/pts; then
            echo "✅ /dev/pts remounted successfully."
        else
            echo "❌ Failed to remount /dev/pts. You may need to remount it manually."
        fi
    else
        echo "✅ /dev/pts is properly mounted on the host."
    fi

    echo "✅ All cleaned up!"
}
remove_hiberfile() {
    if [ -z "$1" ]; then
        echo "Usage: remove_hiberfile /dev/sdXY"
        return 1
    fi
    NTFS_PARTITION="$1"
    sudo ntfsfix "$NTFS_PARTITION"
    sudo ntfs-3g -o remove_hiberfile "$NTFS_PARTITION" /mnt
    if [ $? -eq 0 ]; then
        echo "Hibernation file removed successfully."
        sudo umount /mnt
    else
        echo "Failed to remove hibernation file."
    fi
}

gitcl() {
    if [ ! -d "$HOME/Git" ]; then
        mkdir "$HOME/Git"
    fi
    cd "$HOME/Git" || return
    git clone "$1"
}

clean_cache() {
    local cache_dirs=(
        "$HOME/.cache"
        "/home/mike/.wine/drive_c/users/mike/.thumbnails"
        "/home/mike/.wine/drive_c/users/mike/Temp"
        "/home/mike/Games/the-sims-3/drive_c/users/mike/.thumbnails"
        "/home/mike/Games/the-sims-3/drive_c/users/mike/Temp"
    )
    for dir in "${cache_dirs[@]}"; do
        if [ -d "$dir" ]; then
            echo "Cleaning cache in: $dir"
            /usr/bin/rm -rf "$dir"/*
        else
            echo "Directory does not exist: $dir"
        fi
    done
}

create_project_folder() {
    if [ -z "$1" ]; then
        echo "Usage: create_project_folder <folderName>"
        return 1
    fi
    local folderName="$1"
    local folderPath=~/Documents/Projects/"$folderName"
    mkdir -p "$folderPath"
    if [ "$XDG_SESSION_TYPE" = "wayland" ]; then
        winepath_output=$(winepath --windows "$folderPath")
        echo "$winepath_output" | wl-copy
    else
        winepath_output=$(winepath --windows "$folderPath")
        echo "$winepath_output\\" | xsel -b -i
    fi
}
