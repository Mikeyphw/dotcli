#!/bin/bash

DOTFILES_DIR=".dotfiles"
CONFIG_FILE=".dotsyncrc"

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

# 1️⃣ common/bin → $HOME/.local/bin/<filename without extension>
find "$DOTFILES_DIR/common/bin" -type f | while read -r file; do
  rel="${file#$DOTFILES_DIR/}"
  base="$(basename "$file")"
  name="${base%%.*}"  # Remove extension
  echo "$rel:\$HOME/.local/bin/$name" >> "$CONFIG_FILE"
done

# 2️⃣ common/completions → $HOME/.local/share/zinit/completions/<relative path>
find "$DOTFILES_DIR/common/completions" -type f 2>/dev/null | while read -r file; do
  rel="${file#$DOTFILES_DIR/}"
  base="${rel#common/completions/}"
  echo "$rel:\$HOME/.local/share/zinit/completions/$base" >> "$CONFIG_FILE"
done

# 3️⃣ other common files → $HOME/.common-env/<relative path>
find "$DOTFILES_DIR/common" -type f ! -path "$DOTFILES_DIR/common/bin/*" ! -path "$DOTFILES_DIR/common/completions/*" | while read -r file; do
  rel="${file#$DOTFILES_DIR/}"
  base="${rel#common/}"
  echo "$rel:\$HOME/.common-env/$base" >> "$CONFIG_FILE"
done

# 4️⃣ zshenv.sh → $HOME/.zshenv
#echo "zshenv.sh:\$HOME/.zshenv" >> "$CONFIG_FILE"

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
    echo -n ",$rel:\$HOME/.local/share/zinit/completions/$base" >> "$CONFIG_FILE"
  done

  echo >> "$CONFIG_FILE"
done

echo "[endhosts]" >> "$CONFIG_FILE"

# 5️⃣ Make all common/bin files executable
find "$DOTFILES_DIR/common/bin" -type f -exec chmod +x {} \;

# 6️⃣ platform-specific bin → $HOME/.local/bin/<filename without extension>
for folder in "${HOSTS[@]}"; do
  platform_bin="$DOTFILES_DIR/$folder/bin"
  if [ -d "$platform_bin" ]; then
    find "$platform_bin" -type f | while read -r file; do
      rel="${file#$DOTFILES_DIR/}"
      base="$(basename "$file")"
      name="${base%%.*}"  # Remove extension
      echo "$rel:\$HOME/.local/bin/$name" >> "$CONFIG_FILE"
    done
  fi
done
# 7️⃣ Make all platform-specific bin files executable
for folder in "${HOSTS[@]}"; do
  platform_bin="$DOTFILES_DIR/$folder/bin"
  if [ -d "$platform_bin" ]; then
    find "$platform_bin" -type f -exec chmod +x {} \;
  fi
done

echo "✅ .dotsyncrc generated and common/bin files made executable."
