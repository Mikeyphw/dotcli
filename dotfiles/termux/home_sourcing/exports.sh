# home_sourcing/exports.sh
# Sourced by your shell. Keep this file POSIX-ish.
sv-zip2git() {
  if [ $# -eq 0 ]; then
    echo "Usage: sv-zip2git [flags] <zipfile1> [zipfile2 ...]"
    return 1
  fi

  PROJECT_DIR="$HOME/Mike_SVMods"

  # Separate flags from zip files
  local flags=()
  local zips=()
  for arg in "$@"; do
    case "$arg" in
      -*)
        flags+=("$arg")
        ;;
      *)
        zips+=("-z" "$arg")
        ;;
    esac
  done

  # Run zip2git with all flags and zip inputs together
  zip2git -D -t full "${flags[@]}" "${zips[@]}" -r "$PROJECT_DIR" || return 1

  cd "$PROJECT_DIR" && git push
}
: "${TERMUX__HOME:=$HOME}"
export TERMUX__HOME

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
