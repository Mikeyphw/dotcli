#!/bin/bash

DOTFILES_DIR="$HOME/.dotfiles"
CONFIG_FILE="$DOTFILES_DIR/.dotsyncrc"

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
EOF

# 1️⃣ common/bin → .local/bin/<filename without extension>
find "$DOTFILES_DIR/common/bin" -type f | while read -r file; do
  rel="${file#$DOTFILES_DIR/}"
  base="$(basename "$file")"
  name="${base%%.*}"  # Remove extension
  echo "$rel:.local/bin/$name" >> "$CONFIG_FILE"
done

# 2️⃣ common/completions → .local/share/zinit/completions/<relative path>
find "$DOTFILES_DIR/common/completions" -type f 2>/dev/null | while read -r file; do
  rel="${file#$DOTFILES_DIR/}"
  base="${rel#common/completions/}"
  echo "$rel:.local/share/zinit/completions/$base" >> "$CONFIG_FILE"
done

# 3️⃣ other common files → .common-env/<relative path>
find "$DOTFILES_DIR/common" -type f ! -path "$DOTFILES_DIR/common/bin/*" ! -path "$DOTFILES_DIR/common/completions/*" | while read -r file; do
  rel="${file#$DOTFILES_DIR/}"
  base="${rel#common/}"
  echo "$rel:.common-env/$base" >> "$CONFIG_FILE"
done

echo "[endfiles]" >> "$CONFIG_FILE"
echo "" >> "$CONFIG_FILE"
echo "# Host-specific configurations" >> "$CONFIG_FILE"
echo "[hosts]" >> "$CONFIG_FILE"

# Host folders
declare -A HOSTS=(
  ["mike-550XDA"]="pc"
  ["termux"]="termux"
  ["chroot-env"]="chroot"
)

for host in "${!HOSTS[@]}"; do
  folder="${HOSTS[$host]}"
  echo -n "$host git=NONE files=$folder/*" >> "$CONFIG_FILE"

  # Add completions explicitly
  comps=$(find "$DOTFILES_DIR/$folder/completions" -type f 2>/dev/null)
  for comp in $comps; do
    rel="${comp#$DOTFILES_DIR/}"
    base="${rel#$folder/completions/}"
    echo -n ",$rel:.local/share/zinit/completions/$base" >> "$CONFIG_FILE"
  done

  # Add platform-specific bin files
  platform_bin="$DOTFILES_DIR/$folder/bin"
  if [ -d "$platform_bin" ]; then
    find "$platform_bin" -type f | while read -r file; do
      rel="${file#$DOTFILES_DIR/}"
      base="$(basename "$file")"
      name="${base%%.*}"  # Remove extension
      echo -n ",$rel:.local/bin/$name" >> "$CONFIG_FILE"
    done
  fi

  # Add zsh_plugins mapping
  if [ -f "$DOTFILES_DIR/zsh_plugins" ]; then
    echo -n ",zsh_plugins:.zsh_plugins" >> "$CONFIG_FILE"
  fi

  echo >> "$CONFIG_FILE"
done

echo "[endhosts]" >> "$CONFIG_FILE"

# 4️⃣ Make all common/bin files executable
find "$DOTFILES_DIR/common/bin" -type f -exec chmod +x {} \;

# 5️⃣ Make all platform-specific bin files executable
for folder in "${HOSTS[@]}"; do
  platform_bin="$DOTFILES_DIR/$folder/bin"
  if [ -d "$platform_bin" ]; then
    find "$platform_bin" -type f -exec chmod +x {} \;
  fi
done

echo "✅ .dotsyncrc generated with relative targets and all bin files made executable."
