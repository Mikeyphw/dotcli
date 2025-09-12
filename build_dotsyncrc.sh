#!/bin/bash

DOTFILES_DIR="$HOME/.dotfiles"
MAPPING_FILE="$DOTFILES_DIR/.dotsync.mappings.toml"
PATH="$PATH:$HOME/.cargo/bin"
declare -A HOSTS=(
  ["mike-550XDA"]="pc"
  ["termux"]="termux"
  ["chroot-env"]="chroot"
)

HOSTNAME="$(hostname -s)"
HOST_FOLDER="${HOSTS[$HOSTNAME]}"
HOST_KEY="${HOSTNAME//-/_}"

# Load existing mappings using tq + jq
declare -A EXISTING
if [[ -f "$MAPPING_FILE" ]]; then
  while IFS= read -r key; do
    EXISTING["$key"]=1
  done < <(tq -f "$MAPPING_FILE" -o json | jq -r '
    .common // {} | to_entries[] | .key,
    .hosts // {} | to_entries[] | .value | to_entries[] | .key
  ')
fi

# Helper to check if a file or its parent folder is already mapped
is_mapped() {
  local path="$1"
  [[ -n "${EXISTING[$path]}" ]] && return 0
  for key in "${!EXISTING[@]}"; do
    [[ "$key" == */ && "$path" == "$key"* ]] && return 0
  done
  return 1
}

# Start fresh mapping file
> "$MAPPING_FILE"
echo "# dotsync file mappings" >> "$MAPPING_FILE"
echo "" >> "$MAPPING_FILE"

### COMMON FILES ###
echo "[common]" >> "$MAPPING_FILE"

# Common sourcing files → .common-env/<filename>
find "$DOTFILES_DIR/common/sourcing" -type f | while read -r file; do
  rel="${file#$DOTFILES_DIR/}"
  base="$(basename "$file")"
  if ! is_mapped "$rel"; then
    echo "\"$rel\" = \".common-env/$base\"" >> "$MAPPING_FILE"
  fi
done

# Other common files → preserve structure under .common-env
find "$DOTFILES_DIR/common" -type f ! -path "$DOTFILES_DIR/common/sourcing/*" | while read -r file; do
  rel="${file#$DOTFILES_DIR/}"
  base="${rel#common/}"
  if ! is_mapped "$rel"; then
    echo "\"$rel\" = \".common-env/$base\"" >> "$MAPPING_FILE"
  fi
done

### HOST-SPECIFIC FILES ###
for host in "${!HOSTS[@]}"; do
  folder="${HOSTS[$host]}"
  host_key="${host//-/_}"

  echo "" >> "$MAPPING_FILE"
  echo "[hosts.$host_key]" >> "$MAPPING_FILE"

  # Host sourcing files
  find "$DOTFILES_DIR/$folder/sourcing" -type f | while read -r file; do
    rel="${file#$DOTFILES_DIR/}"
    base="$(basename "$file")"
    if ! is_mapped "$rel"; then
      echo "\"$rel\" = \"$base\"" >> "$MAPPING_FILE"
    fi
  done

  # zshrc.sh → .zshrc
  zshrc="$DOTFILES_DIR/$folder/zshrc.sh"
  if [[ -f "$zshrc" ]]; then
    rel="${zshrc#$DOTFILES_DIR/}"
    if ! is_mapped "$rel"; then
      echo "\"$rel\" = \".zshrc\"" >> "$MAPPING_FILE"
    fi
  fi
done
