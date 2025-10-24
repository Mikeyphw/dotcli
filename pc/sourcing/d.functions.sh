ya() {
  if [[ "$1" == "pack" ]]; then
    shift
    command ya pkg "$@"
  else
    command ya "$@"
  fi
}
chroot_arm64_auto() {
    local rootfs_path="/srv/arm64-root"
    local chroot_user="mike"
    local login_as_root=false
    local start_vnc=false
    local use_boot=false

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
        local mounts=(
            "$rootfs_path/run"
            "$rootfs_path/tmp"
            "$rootfs_path/dev/pts"
            "$rootfs_path/dev/shm"
            "$rootfs_path/dev"
            "$rootfs_path/sys/fs/cgroup"
            "$rootfs_path/sys"
            "$rootfs_path/proc"
        )
        for mnt in "${mounts[@]}"; do
            if mountpoint -q "$mnt"; then
                echo "🔧 Unmounting $mnt..."
                if ! sudo umount -R "$mnt"; then
                    echo "⚠️ Failed to unmount $mnt, killing processes..."
                    sudo fuser -km "$mnt" 2>/dev/null || true
                    sleep 1
                    sudo umount -R "$mnt" 2>/dev/null || true
                fi
            fi
        done
        echo "✅ Cleanup done."
    }
    trap cleanup EXIT INT TERM

    echo "📁 Mounting essential filesystems..."
    sudo mount -t proc /proc "$rootfs_path/proc"
    sudo mount -t sysfs /sys "$rootfs_path/sys"
    sudo mount -t tmpfs tmpfs "$rootfs_path/tmp"
    sudo mount --bind /dev "$rootfs_path/dev"
    sudo mount --bind /dev/pts "$rootfs_path/dev/pts"
    sudo mount --bind /dev/shm "$rootfs_path/dev/shm"
    sudo mount --bind /run "$rootfs_path/run"
    sudo mount --bind /sys/fs/cgroup "$rootfs_path/sys/fs/cgroup"

    echo "🌐 Copying DNS configuration..."
    sudo cp /etc/resolv.conf "$rootfs_path/etc/resolv.conf"

    echo "🚪 Entering chroot as '$chroot_user'..."
    if $start_vnc; then
        sudo chroot "$rootfs_path" /bin/bash -c "su - $chroot_user -c 'vncserver :1 && exec bash'"
    else
        sudo chroot "$rootfs_path" /bin/bash -c "su - $chroot_user"
    fi
}

vdi_mount_tool() {
    local vdi_path=""
    local mount_point=""
    local do_umount=false

    # Parse flags
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --umount|-u)
                do_umount=true
                shift
                ;;
            --vdi|-v)
                vdi_path="$2"
                shift 2
                ;;
            --mountpoint|-m)
                mount_point="$2"
                shift 2
                ;;
            *)
                echo "Unknown option: $1"
                return 1
                ;;
        esac
    done

    if [[ -z "$vdi_path" ]]; then
        echo "Error: VDI path is required. Use --vdi <path>"
        return 1
    fi

    if $do_umount; then
        if [[ -z "$mount_point" ]]; then
            echo "Error: Mount point required for unmounting. Use --mountpoint <path>"
            return 1
        fi

        if mountpoint -q "$mount_point"; then
            sudo umount "$mount_point"
            echo "Unmounted $mount_point"
        else
            echo "Mount point $mount_point is not mounted."
        fi

        sudo qemu-nbd --disconnect /dev/nbd0
        echo "Disconnected /dev/nbd0"
    else
        if [[ -z "$mount_point" ]]; then
            echo "Error: Mount point required. Use --mountpoint <path>"
            return 1
        fi

        sudo modprobe nbd max_part=8
        sudo qemu-nbd --connect=/dev/nbd0 "$vdi_path"
        sleep 2

        # Detect partition
        local part=$(ls /dev/nbd0p* | head -n 1)
        if [[ -z "$part" ]]; then
            echo "Error: No partition found on /dev/nbd0"
            sudo qemu-nbd --disconnect /dev/nbd0
            return 1
        fi

        sudo mkdir -p "$mount_point"
        sudo mount "$part" "$mount_point"
        echo "Mounted $vdi_path ($part) to $mount_point"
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
