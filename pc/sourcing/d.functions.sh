ya() {
  if [[ "$1" == "pack" ]]; then
    shift
    command ya pkg "$@"
  else
    command ya "$@"
  fi
}

# ~/.local/bin/chroot_manjaro_auto
chroot_manjaro_auto() {
    local vdi_path="$HOMEII/VirtualBox VMs/PopOS/PopOS.vdi"
    local device="/dev/nbd0"
    local partition="${device}p1"
    local mount_point="/mnt/manjaro"
    local start_vnc=false
    local login_as_root=false
    local use_boot=false
    local chroot_user="mike"

    for arg in "$@"; do
        case "$arg" in
            (--vnc) start_vnc=true ;;
            (--root) login_as_root=true ;;
            (--boot) use_boot=true ;;
        esac
    done
    if $login_as_root; then
        chroot_user="root"
    fi

    cleanup() {
        echo "🚿 Cleaning up..."
        # Try normal unmount
        if ! sudo umount -R "$mount_point" 2>/dev/null; then
            echo "⚠️ Failed to unmount $mount_point, killing processes..."
            sudo fuser -km "$mount_point" 2>/dev/null || true
            sleep 1
            sudo umount -R "$mount_point" 2>/dev/null || true
        fi
        sudo qemu-nbd --disconnect "$device" 2>/dev/null || true
        sleep 1
        echo "✅ Cleanup done."
    }
    trap cleanup EXIT INT TERM

    echo "🔌 Loading nbd kernel module..."
    if ! sudo modprobe nbd max_part=8; then
        echo "❌ Failed to load nbd kernel module."
        trap - EXIT
        return 1
    fi

    echo "🔗 Connecting VDI to $device..."
    if ! sudo qemu-nbd --connect="$device" "$vdi_path"; then
        echo "❌ Failed to connect VDI to $device."
        trap - EXIT
        return 1
    fi

    # Ensure mountpoint is clean before proceeding
    if mountpoint -q "$mount_point"; then
        echo "⚠️ $mount_point is already mounted, unmounting..."
        if ! sudo umount -R "$mount_point"; then
            echo "⚠️ Force killing processes holding $mount_point..."
            sudo fuser -km "$mount_point" 2>/dev/null || true
            sleep 1
            sudo umount -R "$mount_point" || {
                echo "❌ Could not unmount $mount_point, aborting."
                trap - EXIT
                cleanup
                return 1
            }
        fi
    fi

    echo "📦 Mounting Btrfs subvolume '@'..."
    sudo mkdir -p "$mount_point"
    if ! sudo mount -o subvol=@ "$partition" "$mount_point"; then
        echo "❌ Failed to mount subvolume '@'."
        trap - EXIT
        cleanup
        return 1
    fi

    echo "📁 Mounting subvolume '@home'..."
    sudo mkdir -p "$mount_point/home"
    sudo mount -o subvol=@home "$partition" "$mount_point/home" || \
        echo "⚠️ Failed to mount '@home' subvolume. Continuing."

    echo "🚪 Entering systemd-nspawn as '$chroot_user'..."
    if $use_boot; then
        if $login_as_root; then
            sudo systemd-nspawn -D "$mount_point" --boot
        else
            sudo systemd-nspawn -D "$mount_point" --boot --setenv=USER="$chroot_user"
        fi
    else
        if $start_vnc; then
            sudo systemd-nspawn -D "$mount_point" -u "$chroot_user" \
                /bin/bash -c "vncserver :1 && exec bash"
        else
            sudo systemd-nspawn -D "$mount_point" -u "$chroot_user"
        fi
    fi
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
