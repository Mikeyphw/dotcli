#!/bin/bash

DOTFILES_DIR="$HOME/.dotfiles"
CONFIG_FILE="$DOTFILES_DIR/.dotsyncrc"
TEMP_SCRIPT="$DOTFILES_DIR/source-symlinked-env.sh"
#HOSTNAME="$(hostname -s)"

# Host folders
declare -A HOSTS=(
  ["mike-550XDA"]="pc"
  ["termux"]="termux"
  ["chroot-env"]="chroot"
)

HOST_FOLDER="${HOSTS[$HOSTNAME]}"

# Start config
cat <<EOF > "$CONFIG_FILE"
#
# dotsync configuration file
# https://github.com/dotphiles/dotsync
#

# Location of your dotfiles in \$HOME
DOTFILES=.dotfiles

# Dotfiles to symlink globally (shared across all hosts)
[files]
zsh.env:zsh.env
EOF

# 1️⃣ Map common/sourcing → .common-env/<filename>
find "$DOTFILES_DIR/common/sourcing" -type f | while read -r file; do
  base="$(basename "$file")"
  rel="${file#$DOTFILES_DIR/}"
  echo "$rel:.common-env/$base" >> "$CONFIG_FILE"
done

# 2️⃣ Map other common files → preserve structure under .common-env
find "$DOTFILES_DIR/common" -type f ! -path "$DOTFILES_DIR/common/sourcing/*" | while read -r file; do
  rel="${file#$DOTFILES_DIR/}"
  base="${rel#common/}"
  echo "$rel:.common-env/$base" >> "$CONFIG_FILE"
done

echo "[endfiles]" >> "$CONFIG_FILE"
echo "" >> "$CONFIG_FILE"
echo "# Host-specific configurations" >> "$CONFIG_FILE"
echo "[hosts]" >> "$CONFIG_FILE"

# 3️⃣ Host-specific mappings
for host in "${!HOSTS[@]}"; do
  folder="${HOSTS[$host]}"
  echo -n "$host git=NONE files=" >> "$CONFIG_FILE"

  # Map host sourcing files directly to $HOME
  first=true
  find "$DOTFILES_DIR/$folder/sourcing" -type f | while read -r file; do
    base="$(basename "$file")"
    rel="${file#$DOTFILES_DIR/}"
    if $first; then
      echo -n "$rel:$base" >> "$CONFIG_FILE"
      first=false
    else
      echo -n ",$rel:$base" >> "$CONFIG_FILE"
    fi
  done

  # Map zshrc.sh → .zshrc (without extension), exclude zshrc.sh symlink
  zshrc_file="$DOTFILES_DIR/$folder/zshrc.sh"
  if [ -f "$zshrc_file" ]; then
    rel="${zshrc_file#$DOTFILES_DIR/}"
    echo -n ",$rel:.zshrc" >> "$CONFIG_FILE"
  fi

  echo >> "$CONFIG_FILE"
done

echo "[endhosts]" >> "$CONFIG_FILE"

# 4️⃣ Make all bin files executable if needed
for path in "$DOTFILES_DIR/common/bin" "${HOSTS[@]/#/$DOTFILES_DIR/}/bin"; do
  if [ -d "$path" ]; then
    find "$path" -type f | while read -r file; do
      [ ! -x "$file" ] && chmod +x "$file"
    done
  fi
done

# 5️⃣ Ensure zshrc.sh and source zsh.env first
if [[ -n "$HOST_FOLDER" ]]; then
  zshrc_file="$DOTFILES_DIR/$HOST_FOLDER/zshrc.sh"

  # Create zshrc.sh if it doesn't exist
  [ ! -f "$zshrc_file" ] && touch "$zshrc_file"

  # Function to prepend a line if missing
  ensure_source_line_first() {
    local line="$1"
    if ! grep -Fxq "$line" "$zshrc_file"; then
      tmp_file="$(mktemp)"
      echo "$line" > "$tmp_file"
      cat "$zshrc_file" >> "$tmp_file"
      mv "$tmp_file" "$zshrc_file"
    fi
  }

  # Source zsh.env first
  zsh_env_line='[[ -f "$HOME/zsh.env" ]] && source "$HOME/zsh.env"'
  ensure_source_line_first "$zsh_env_line"

  # Function to append line if missing
  ensure_source_line() {
    local line="$1"
    grep -Fxq "$line" "$zshrc_file" || echo "$line" >> "$zshrc_file"
  }

  # Source common/sourcing files from .common-env
  find "$DOTFILES_DIR/common/sourcing" -type f | while read -r file; do
    base="$(basename "$file")"
    line="[[ -f \"\$HOME/.common-env/$base\" ]] && source \"\$HOME/.common-env/$base\""
    ensure_source_line "$line"
  done

  # Source host-specific sourcing files from $HOME
  find "$DOTFILES_DIR/$HOST_FOLDER/sourcing" -type f | while read -r file; do
    base="$(basename "$file")"
    line="[[ -f \"\$HOME/$base\" ]] && source \"\$HOME/$base\""
    ensure_source_line "$line"
  done
fi
