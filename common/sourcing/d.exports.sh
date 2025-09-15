# ─── Base Paths ─────────────────────────────────────────────
typeset -A DTF_PATHS

DTF_PATHS=(
  COMMON   "$HOME/.dotfiles/common"
  PC       "$HOME/.dotfiles/pc"
  TERMUX   "$HOME/.dotfiles/termux"
  CHROOT   "$HOME/.dotfiles/chroot"
  CURRENT  "$HOME/.dotfiles/$HOSTFOLDER"
)

# Export base paths
for key in ${(k)DTF_PATHS}; do
  export "DTF_$key=${DTF_PATHS[$key]}"
done

# ─── Bin Paths ───────────────────────────────────────────────
export DTF_BIN_COMMON="$HOME/.local/bin/common"         # Custom bin for COMMON
export DTF_BIN_CURRENT="$HOME/.local/bin/specific"      # Custom bin for CURRENT

for key in PC TERMUX CHROOT; do
  export "DTF_BIN_$key=${DTF_PATHS[$key]}/bin"
done

# ─── Sourcing Scripts ────────────────────────────────────────
# CURRENT uses local files outside dotfiles
export DTF_AUTOSTART_CURRENT="$HOME/.autostart"
export DTF_ALIASES_CURRENT="$HOME/.aliases"
export DTF_EXPORTS_CURRENT="$HOME/.exports"
export DTF_FUNCTIONS_CURRENT="$HOME/.functions"
export DTF_ZSHCONFIG_CURRENT="$HOME/.zshrc"

# COMMON sourcing scripts
export DTF_AUTOSTART_COMMON="$DTF_COMMON/sourcing/d.autostart.sh"
export DTF_ALIASES_COMMON="$DTF_COMMON/sourcing/d.aliases.sh"
export DTF_EXPORTS_COMMON="$DTF_COMMON/sourcing/d.exports.sh"
export DTF_FUNCTIONS_COMMON="$DTF_COMMON/sourcing/d.functions.sh"

# Environment-specific sourcing scripts
for key in PC TERMUX CHROOT; do
  export "DTF_AUTOSTART_$key=${DTF_PATHS[$key]}/sourcing/d.autostart.sh"
  export "DTF_ALIASES_$key=${DTF_PATHS[$key]}/sourcing/d.aliases.sh"
  export "DTF_EXPORTS_$key=${DTF_PATHS[$key]}/sourcing/d.exports.sh"
  export "DTF_FUNCTIONS_$key=${DTF_PATHS[$key]}/sourcing/d.functions.sh"
  export "DTF_ZSHCONFIG_$key=${DTF_PATHS[$key]}/zshrc.sh"
done

dtf_debug() {
  echo "── DTF Paths ──"
  for key in ${(k)DTF_PATHS}; do
    echo "$key: ${DTF_PATHS[$key]}"
  done
  echo "── Bin Paths ──"
  env | grep '^DTF_BIN_'
  echo "── Sourcing Scripts ──"
  env | grep '^DTF_.*_CURRENT='
  env | grep '^DTF_.*_COMMON='
  env | grep '^DTF_.*_PC='
  env | grep '^DTF_.*_TERMUX='
  env | grep '^DTF_.*_CHROOT='
}


# ─── Local Paths ─────────────────────────────────────────────────
export LOCAL_BIN="$HOME/.local/bin"
export LOCAL_SHARE="$HOME/.local/share"
export MYSCRIPTS="$LOCAL_BIN/myScripts"

# ─── IP Addresses ────────────────────────────────────────────────
export IP_PC="192.168.15.15"
export IP_MOBILE="192.168.15.20"
export IP_TV="192.168.15.9"

# ─── Application Configs ─────────────────────────────────────────
export RCCONFIG="$HOME/.config/rclone/rclone.conf"

export CMN_BIN="$ZSHENV/common/bin"
export PATH="$PATH:$CMN_BIN"
