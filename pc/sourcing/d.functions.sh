ya() {
  if [[ "$1" == "pack" ]]; then
    shift
    command ya pkg "$@"
  else
    command ya "$@"
  fi
}

# ~/.local/bin/chroot_manjaro_auto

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
