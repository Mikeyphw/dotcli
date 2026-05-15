# home_sourcing/exports.sh
# Shell exports for PC. Keep secrets out of here.

# ─── Paths / Folders ───────────────────────────────────────────────
export MEDIA="/media/${USER}"
export DESKTOP="${DESKTOP:-$HOME/Desktop}"
export DOWNLOADS="${DOWNLOADS:-$HOME/Downloads}"
export VIDEOS="${VIDEOS:-$HOME/Videos}"
export DOCUMENTS="${DOCUMENTS:-$HOME/Documents}"
export MUSIC="${MUSIC:-$HOME/Music}"
export PICTURES="${PICTURES:-$HOME/Pictures}"
export GIT_FOLDER="${GIT_FOLDER:-$HOME/Git}"
export GAMES="${GAMES:-$HOME/Games}"
export DWHELPER="${DWHELPER:-$HOME/dwhelper}"

# If you mount your phone via GVFS, this path only exists when mounted.
# Prefer setting MOBILE_MOUNT yourself (per session) instead of baking a static host here.
export MOBILE_MOUNT="${MOBILE_MOUNT:-/run/user/1000/gvfs}"

# Waydroid
export WAYDROID_ROOT="${WAYDROID_ROOT:-$HOME/.local/share/waydroid/data}"
export WAYDROID_SD="${WAYDROID_SD:-$WAYDROID_ROOT/media/0}"
export WAYDROID_APP_DATA="${WAYDROID_APP_DATA:-$WAYDROID_ROOT/data}"
export CHROOT="${CHROOT:-$WAYDROID_ROOT/local/tmp/chrootubuntu}"

# Game-related
export HOMEII="${HOMEII:-/media/mike/HomeII}"
export AOMX="${AOMX:-$HOME/Games/age-of-mythology-extended-edition/drive_c/Program Files/Age.of.Mythology.Extended.Edition.v2.8}"
export STARDEWMODS="${STARDEWMODS:-$HOME/.var/app/io.github.Adda0.Stardrop/config/Stardrop/Data/Selected Mods}"
export STARDEW_SMAPI_BIN="${STARDEW_SMAPI_BIN:-$GAMES/gog/stardew-valley/game/StardewModdingAPI}"
export FAVORITES="${FAVORITES:-$HOME/.wine/drive_c/users/${USER}/Favorites}"
export WIN10_VDI="${WIN10_VDI:-$HOMEII/VirtualBox_VMs/Win10/Win10.vdi}"

# Android dev
export ANDROID_NDK_ROOT="${ANDROID_NDK_ROOT:-$HOME/.local/share/android-ndk/android-ndk-r25}"
export ANDROID_API="${ANDROID_API:-21}"
export TERMUX="${TERMUX:-/data/data/com.termux/files/home}"
export OMP_THEME="${OMP_THEME:-craver.sweetdracula-ui.omp.json}"

# ─── PATH (idempotent) ────────────────────────────────────────────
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

path_prepend "$HOME/bin"
path_prepend "$HOME/.local/bin"
path_append  "$HOME/.local/bin/myScripts"
path_prepend "$HOME/.cargo/bin"

# Flatpak exports (exist on many systems)
path_append "$HOME/.local/share/flatpak/exports/bin"
path_append "/var/lib/flatpak/exports/bin"

export PATH

# ─── Secrets (local, untracked) ────────────────────────────────────
# Put secrets in: ~/.config/secrets/env (chmod 600) and add it to .gitignore.
# Example: export GMAIL_APP_PASSWORD="...."
if [ -f "$HOME/.config/secrets/env" ]; then
  # shellcheck disable=SC1090
  . "$HOME/.config/secrets/env"
fi
