# home_sourcing/exports.sh
# Sourced by your shell. Keep this file POSIX-ish.
sv-zip2git() {
  if [ $# -eq 0 ]; then
    echo "Usage: sv-zip2git [flags] <zipfile1> [zipfile2 ...] -D <dirpath>"
    return 1
  fi

  local project_dir="${ZIP2GIT_REPO:-$HOME/Mike_SVMods}"

  local flags=()
  local zips=()
  local test_zips=()
  local dir_path=""

  while [[ $# -gt 0 ]]; do
    case "$1" in
      -D)
        shift
        if [[ $# -eq 0 ]]; then
          echo "Error: -D requires a directory path"
          return 1
        fi
        dir_path="$1"
        ;;
      -*)
        flags+=("$1")
        ;;
      *)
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
    zip2git -D -t full "${flags[@]}" "${zips[@]}" -r "$project_dir" || return 1
  fi

  # Run zip2git for test zips separately
  if [[ ${#test_zips[@]} -gt 0 ]]; then
    zip2git -D -t patch "${flags[@]}" "${test_zips[@]}" -r "$project_dir" || return 1
  fi

  cd "$project_dir" && git push
}
: "${TERMUX__HOME:=$HOME}"
export TERMUX__HOME
export ZIP2GIT_REPO="${ZIP2GIT_REPO:-$HOME/Mike_SVMods}"

path_prepend() {
  [ -d "$1" ] || return 0
  case ":${PATH-}:" in
    *":$1:"*) return 0 ;;
    "") PATH="$1" ;;
    *) PATH="$1:$PATH" ;;
  esac
}

path_append() {
  [ -d "$1" ] || return 0
  case ":${PATH-}:" in
    *":$1:"*) return 0 ;;
    "") PATH="$1" ;;
    *) PATH="$PATH:$1" ;;
  esac
}

export GEM_HOME="${GEM_HOME:-$TERMUX__HOME/.gem}"
path_prepend "$GEM_HOME/bin"

path_prepend "$TERMUX__HOME/.local/bin"
path_prepend "$TERMUX__HOME/bin"
path_append  "$TERMUX__HOME/.cargo/bin"

path_append "/system/bin"
path_append "/data/adb/ksu/bin"
path_append "/data/local/tmp"

export PATH

export SD="${SD:-$TERMUX__HOME/storage/shared}"
export SD_EXT="${SD_EXT:-/storage/placeholder}"
export MODULES="${MODULES:-/data/adb/modules}"
export APPSDATA="${APPSDATA:-/data/data}"
export UBUNTU="${UBUNTU:-/data/local/tmp/chrootubuntu}"
export UBUNTU_HOME="${UBUNTU_HOME:-/data/local/tmp/chrootubuntu/home/mike/}"
export LOCAL_TMP="${LOCAL_TMP:-/data/local/tmp}"
export LOGS="${LOGS:-/sdcard/.logs}"

export TASKER="${TASKER:-$TERMUX__HOME/.termux/tasker}"
export BOOT="${BOOT:-$TERMUX__HOME/.termux/boot}"

export DOCUMENTS="${DOCUMENTS:-$SD/Documents}"
export DOWNLOAD="${DOWNLOAD:-$SD/Download}"
export PICTURES="${PICTURES:-$SD/Pictures}"
export VIDEOS="${VIDEOS:-$SD/Movies}"
