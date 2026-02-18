# home_sourcing/functions.sh
# Larger helpers.

sv-zip2git() {
  if [ $# -eq 0 ]; then
    echo "Usage: sv-zip2git [flags] <zipfile1> [zipfile2 ...] [-D <dirpath>]"
    return 1
  fi

  PROJECT_DIR="$HOME/Mike_SVMods"

  local flags=()
  local zips=()
  local test_zips=()
  local dir_path=""

  # Separate flags, directory, and zip files
  while [[ $# -gt 0 ]]; do
    case "$1" in
      -D)
        shift
        dir_path="$1"
        ;;
      -*)
        flags+=("$1")
        ;;
      *)
        # Only accept .zip files starting with Mike_SVMods
        if [[ "$1" == Mike_SVMods*.zip ]]; then
          if [[ "$1" == Mike_SVMods_subdir_Tests*.zip ]]; then
            test_zips+=("-z" "$1")
          else
            zips+=("-z" "$1")
          fi
        fi
        ;;
    esac
    shift
  done

  # If directory flag is provided, add its zips
  if [[ -n "$dir_path" && -d "$dir_path" ]]; then
    for file in "$dir_path"/*.zip; do
      [[ -e "$file" ]] || continue
      base=$(basename "$file")
      if [[ "$base" == Mike_SVMods*.zip ]]; then
        if [[ "$base" == Mike_SVMods_subdir_Tests*.zip ]]; then
          test_zips+=("-z" "$file")
        else
          zips+=("-z" "$file")
        fi
      fi
    done
  fi

  # Run zip2git for main zips
  if [[ ${#zips[@]} -gt 0 ]]; then
    zip2git -D -t full "${flags[@]}" "${zips[@]}" -r "$PROJECT_DIR" || return 1
  fi

  # Run zip2git for test zips separately
  if [[ ${#test_zips[@]} -gt 0 ]]; then
    zip2git -D -t patch "${flags[@]}" "${test_zips[@]}" -r "$PROJECT_DIR" || return 1
  fi

  cd "$PROJECT_DIR" && git push
}

ya() {
  if [[ "$1" == "pack" ]]; then
    shift
    command ya pkg "$@"
  else
    command ya "$@"
  fi
}

vdi_mount_tool() {
  emulate -L zsh
  setopt pipefail

  local vdi_path=""
  local mount_point=""
  local do_umount=false
  local device=""
  local part=""
  local readonly=false

  while [[ $# -gt 0 ]]; do
    case "$1" in
      --umount|-u) do_umount=true; shift ;;
      --vdi|-v) vdi_path="$2"; shift 2 ;;
      --mountpoint|-m) mount_point="$2"; shift 2 ;;
      --device|-d) device="$2"; shift 2 ;;
      --part|-p) part="$2"; shift 2 ;;          # e.g. nbd0p2 (or full /dev/nbd0p2)
      --readonly|-r) readonly=true; shift ;;
      *) print -u2 -- "Unknown option: $1"; return 1 ;;
    esac
  done

  [[ -n "$vdi_path" ]] || { print -u2 -- "Error: --vdi <path> required"; return 1; }
  command -v qemu-nbd >/dev/null 2>&1 || { print -u2 -- "Missing: qemu-nbd"; return 127; }
  command -v mountpoint >/dev/null 2>&1 || { print -u2 -- "Missing: mountpoint"; return 127; }

  # Pick a free nbd device if not specified
  if [[ -z "$device" ]]; then
    local i cand
    for i in {0..15}; do
      cand="/dev/nbd${i}"
      [[ -b "$cand" ]] || continue
      if ! lsblk -n "$cand" >/dev/null 2>&1; then
        device="$cand"
        break
      fi
      # If lsblk works, ensure it's not connected (no partitions)
      if [[ -z "$(lsblk -n -o NAME "$cand" 2>/dev/null | tail -n +2)" ]]; then
        device="$cand"
        break
      fi
    done
  fi

  [[ -n "$device" ]] || { print -u2 -- "Error: no free /dev/nbdX found (try --device)"; return 1; }

  if $do_umount; then
    [[ -n "$mount_point" ]] || { print -u2 -- "Error: --mountpoint required for unmount"; return 1; }

    if mountpoint -q "$mount_point"; then
      sudo umount "$mount_point" || return 1
      print -- "Unmounted $mount_point"
    else
      print -- "Mount point not mounted: $mount_point"
    fi

    sudo qemu-nbd --disconnect "$device" >/dev/null 2>&1 || true
    print -- "Disconnected $device"
    return 0
  fi

  [[ -n "$mount_point" ]] || { print -u2 -- "Error: --mountpoint <path> required"; return 1; }

  local ro_flag=()
  $readonly && ro_flag=(--read-only)

  sudo modprobe nbd max_part=16 >/dev/null 2>&1 || true
  sudo qemu-nbd "${ro_flag[@]}" --connect="$device" "$vdi_path" || return 1

  # Best effort: settle partitions
  sudo partprobe "$device" >/dev/null 2>&1 || true
  command -v udevadm >/dev/null 2>&1 && sudo udevadm settle >/dev/null 2>&1 || true

  # Determine partition
  local part_path=""
  if [[ -n "$part" ]]; then
    part_path="$part"
    [[ "$part_path" == /dev/* ]] || part_path="/dev/$part_path"
  else
    part_path="$(ls "${device}"p* 2>/dev/null | head -n 1)"
  fi

  if [[ -z "$part_path" || ! -b "$part_path" ]]; then
    print -u2 -- "Error: no partition found on $device (try --part nbdXpY)"
    sudo qemu-nbd --disconnect "$device" >/dev/null 2>&1 || true
    return 1
  fi

  sudo mkdir -p "$mount_point" || { sudo qemu-nbd --disconnect "$device" >/dev/null 2>&1 || true; return 1; }
  sudo mount "$part_path" "$mount_point" || { sudo qemu-nbd --disconnect "$device" >/dev/null 2>&1 || true; return 1; }

  print -- "Mounted: $vdi_path -> $part_path at $mount_point (device=$device)"
}

remove_hiberfile() {
  emulate -L zsh
  setopt pipefail

  local ntfs_part="${1:-}"
  local mnt="${2:-/mnt}"
  [[ -n "$ntfs_part" ]] || { print -u2 -- "Usage: remove_hiberfile /dev/sdXY [/mntpoint]"; return 2; }

  command -v ntfsfix >/dev/null 2>&1 || { print -u2 -- "Missing: ntfsfix"; return 127; }
  command -v ntfs-3g >/dev/null 2>&1 || { print -u2 -- "Missing: ntfs-3g"; return 127; }

  sudo mkdir -p "$mnt" || return 1
  sudo ntfsfix "$ntfs_part" || return 1
  sudo ntfs-3g -o remove_hiberfile "$ntfs_part" "$mnt" || { print -u2 -- "Failed to remove hiberfile"; return 1; }
  sudo umount "$mnt" >/dev/null 2>&1 || true
  print -- "Hibernation file removed from $ntfs_part"
}

gitcl() {
  local url="${1:-}"
  [[ -n "$url" ]] || { print -u2 -- "Usage: gitcl <repo-url> [git args...]"; return 2; }
  mkdir -p "$HOME/Git" && cd "$HOME/Git" || return 1
  shift || true
  git clone "$url" "$@"
}

clean_cache() {
  emulate -L zsh
  setopt nullglob

  local cache_dirs=(
    "$HOME/.cache"
    "$HOME/.wine/drive_c/users/mike/.thumbnails"
    "$HOME/.wine/drive_c/users/mike/Temp"
    "$HOME/Games/the-sims-3/drive_c/users/mike/.thumbnails"
    "$HOME/Games/the-sims-3/drive_c/users/mike/Temp"
  )

  local dir
  for dir in "${cache_dirs[@]}"; do
    if [[ -d "$dir" ]]; then
      print -- "Cleaning: $dir"
      rm -rf -- "${dir:?}/"* 2>/dev/null || true
    fi
  done
}

create_project_folder() {
  emulate -L zsh
  local name="${1:-}"
  [[ -n "$name" ]] || { print -u2 -- "Usage: create_project_folder <folderName>"; return 2; }

  local folder_path="$HOME/Documents/Projects/$name"
  mkdir -p "$folder_path" || return 1

  command -v winepath >/dev/null 2>&1 || { print -u2 -- "Missing: winepath"; return 127; }
  local win_path
  win_path="$(winepath --windows "$folder_path")" || return 1

  if [[ "${XDG_SESSION_TYPE:-}" == "wayland" ]] && command -v wl-copy >/dev/null 2>&1; then
    print -r -- "$win_path" | wl-copy
  elif command -v xsel >/dev/null 2>&1; then
    print -r -- "${win_path}\\" | xsel -b -i
  else
    print -r -- "$win_path"
  fi
}
