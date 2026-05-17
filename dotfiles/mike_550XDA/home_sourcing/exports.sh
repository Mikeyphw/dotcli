# Managed by dotcli. Do not edit managed entries here.
_dotcli_shell_assets_root="${XDG_CONFIG_HOME:-$HOME/.config}/dotcli/generated/shell-assets/${DOTCLI_CURRENT_HOST:-unknown}/${DOTCLI_CURRENT_CONTEXT:-user}"
[[ -r "$_dotcli_shell_assets_root/host-exports.sh" ]] && source "$_dotcli_shell_assets_root/host-exports.sh"
unset _dotcli_shell_assets_root

# Unmanaged content below.
# home_sourcing/exports.sh
# Shell exports for PC. Keep secrets out of here.

# ─── Paths / Folders ───────────────────────────────────────────────

# If you mount your phone via GVFS, this path only exists when mounted.
# Prefer setting MOBILE_MOUNT yourself (per session) instead of baking a static host here.

# Waydroid

# Game-related

# Android dev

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
