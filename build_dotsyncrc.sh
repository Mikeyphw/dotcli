#!/bin/bash

DOTFILES_DIR="$HOME/.dotfiles"
CONFIG_FILE="$DOTFILES_DIR/.dotsyncrc.toml"

# Host mappings
declare -A HOSTS=(
  ["mike-550XDA"]="pc"
  ["termux"]="termux"
  ["chroot-env"]="chroot"
)
declare -A HOST_IPS=(
  ["mike-550XDA"]="192.168.15.15"
  ["termux"]="192.168.15.20"
  ["chroot-env"]="192.168.15.20"
)
declare -A HOST_PORTS=(
  ["mike-550XDA"]="22"
  ["termux"]="8022"
  ["chroot-env"]="8022"
)

HOSTNAME="$(hostname -s)"
HOST_FOLDER="${HOSTS[$HOSTNAME]}"
HOST_KEY="${HOSTNAME//-/_}"

# Start config file
{
  echo "# dotsync configuration file"
  echo "# https://github.com/dotphiles/dotsync"
  echo ""
  echo 'dotfiles_dir = ".dotfiles"'
  echo ""
  echo "[files]"
  echo '"config.sh" = ".zsh.env"'
  echo '"d.zsh_plugins.sh" = "d.zsh_plugins.sh"'
} > "$CONFIG_FILE"

# Map common/sourcing files → .common-env/<filename>
find "$DOTFILES_DIR/common/sourcing" -type f | while read -r file; do
  base="$(basename "$file")"
  rel="${file#$DOTFILES_DIR/}"
  echo "\"$rel\" = \".common-env/$base\"" >> "$CONFIG_FILE"
done

# Map other common files → preserve structure under .common-env
find "$DOTFILES_DIR/common" -type f ! -path "$DOTFILES_DIR/common/sourcing/*" | while read -r file; do
  rel="${file#$DOTFILES_DIR/}"
  base="${rel#common/}"
  echo "\"$rel\" = \".common-env/$base\"" >> "$CONFIG_FILE"
done

# Host-specific sections
for host in "${!HOSTS[@]}"; do
  folder="${HOSTS[$host]}"
  host_key="${host//-/_}"

  echo "" >> "$CONFIG_FILE"
  echo "[hosts.$host_key]" >> "$CONFIG_FILE"
  echo 'git = "ANY"' >> "$CONFIG_FILE"

  # Add IP and port
  ip="${HOST_IPS[$host]}"
  port="${HOST_PORTS[$host]}"
  [[ -n "$ip" ]] && echo "ip = \"$ip\"" >> "$CONFIG_FILE"
  [[ -n "$port" ]] && echo "port = $port" >> "$CONFIG_FILE"

  echo "" >> "$CONFIG_FILE"
  echo "[hosts.$host_key.files]" >> "$CONFIG_FILE"

  # Host sourcing files
  find "$DOTFILES_DIR/$folder/sourcing" -type f | while read -r file; do
    rel="${file#$DOTFILES_DIR/}"
    base="$(basename "$file")"
    echo "\"$rel\" = \"$base\"" >> "$CONFIG_FILE"
  done

  # zshrc.sh → .zshrc
  zshrc_file="$DOTFILES_DIR/$folder/zshrc.sh"
  if [ -f "$zshrc_file" ]; then
    rel="${zshrc_file#$DOTFILES_DIR/}"
    echo "\"$rel\" = \".zshrc\"" >> "$CONFIG_FILE"
  fi
done

# Make all bin files executable
find "$DOTFILES_DIR/common/bin" -type f -exec chmod +x {} \;
for folder in "${HOSTS[@]}"; do
  bin_path="$DOTFILES_DIR/$folder/bin"
  [ -d "$bin_path" ] && find "$bin_path" -type f -exec chmod +x {} \;
done

# Ensure zshrc.sh exists and sources correctly
if [[ -n "$HOST_FOLDER" ]]; then
  zshrc_file="$DOTFILES_DIR/$HOST_FOLDER/zshrc.sh"
  [ ! -f "$zshrc_file" ] && touch "$zshrc_file"

  # Prepend zsh.env sourcing
  zsh_env_line='[[ -f "$HOME/zsh.env" ]] && source "$HOME/zsh.env"'
  if ! grep -Fxq "$zsh_env_line" "$zshrc_file"; then
    tmp_file="$(mktemp)"
    echo "$zsh_env_line" > "$tmp_file"
    cat "$zshrc_file" >> "$tmp_file"
    mv "$tmp_file" "$zshrc_file"
  fi

  # Function to append sourcing line if missing
  ensure_source_line() {
    local line="$1"
    grep -Fxq "$line" "$zshrc_file" || echo "$line" >> "$zshrc_file"
  }

  # Source common files in priority order
  find "$DOTFILES_DIR/common/sourcing" -type f | sort | while read -r file; do
    base="$(basename "$file")"
    line="[[ -f \"\$HOME/.common-env/$base\" ]] && source \"\$HOME/.common-env/$base\""
    [[ "$base" == *export* ]] && ensure_source_line "$line"
  done

  find "$DOTFILES_DIR/common/sourcing" -type f | sort | while read -r file; do
    base="$(basename "$file")"
    line="[[ -f \"\$HOME/.common-env/$base\" ]] && source \"\$HOME/.common-env/$base\""
    [[ "$base" == *alias* ]] && ensure_source_line "$line"
  done

  find "$DOTFILES_DIR/common/sourcing" -type f | sort | while read -r file; do
    base="$(basename "$file")"
    [[ "$base" == *export* || "$base" == *alias* ]] && continue
    line="[[ -f \"\$HOME/.common-env/$base\" ]] && source \"\$HOME/.common-env/$base\""
    ensure_source_line "$line"
  done

  # Source host-specific files
  find "$DOTFILES_DIR/$HOST_FOLDER/sourcing" -type f | sort | while read -r file; do
    base="$(basename "$file")"
    line="[[ -f \"\$HOME/$base\" ]] && source \"\$HOME/$base\""
    ensure_source_line "$line"
  done
fi
