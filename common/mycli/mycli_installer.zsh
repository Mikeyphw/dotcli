#!/usr/bin/env zsh

# 📁 Define paths relative to this script
local script_dir="${0:A:h}"
local functions_file="$script_dir/mycli-functions.zsh"
local completion_dir="$HOME/.zsh/completions"
local installation_dir="$HOME/.mycli"

# 🛠️ Create completion directory
mkdir -p "$completion_dir"
mkdir -p "$installation_dir"

# 🔁 Define sync_or_write function
sync_or_write() {
  local content="$1"
  local dest="$2"
  local tmp="$(mktemp)"
  echo "$content" > "$tmp"

  if [[ -f "$dest" ]]; then
    echo "🔄 Syncing changes to $dest via rsync..."
    rsync -a --checksum "$tmp" "$dest"
  else
    echo "📝 Creating new file: $dest"
    cp "$tmp" "$dest"
  fi

  rm -f "$tmp"
}

# === Completion dispatcher ===
sync_or_write "$(cat <<'EOF'
#compdef mycli
_arguments \
  "1:Subcommand:(compress backup edit replace cliprun help)" \
  "*::Arguments:->args"

case $words[1] in
  compress) _mycli_compress ;;
  backup)   _mycli_backup ;;
  edit)     _mycli_edit ;;
  replace)  _mycli_replace ;;
  cliprun)  _mycli_cliprun ;;
  help)     _message "Displays help for mycli subcommands" ;;
esac
EOF
)" "$completion_dir/_mycli"

# === Subcommand completions ===
sync_or_write "$(cat <<'EOF'
#compdef mycli compress
_arguments "--help[Show help message]" ":PDF file:_files -g *.pdf"
EOF
)" "$completion_dir/_mycli_compress"

sync_or_write "$(cat <<'EOF'
#compdef mycli backup
_arguments \
  "--help[Show help message]" \
  "--restore[Restore from backup]" \
  "--undo[Remove backup]" \
  ":File or directory:_files"
EOF
)" "$completion_dir/_mycli_backup"

sync_or_write "$(cat <<'EOF'
#compdef mycli edit
_arguments \
  "--help[Show help message]" \
  "--undo[Restore previous version]" \
  "*:Files to edit:_files -g *.sh"
EOF
)" "$completion_dir/_mycli_edit"

sync_or_write "$(cat <<'EOF'
#compdef mycli replace
_arguments \
  "--help[Show help message]" \
  "--undo[Restore deleted file]" \
  ":File to delete and reopen:_files"
EOF
)" "$completion_dir/_mycli_replace"

sync_or_write "$(cat <<'EOF'
#compdef mycli cliprun
_arguments \
  "--help[Show help message]" \
  "-a[Append output to clipboard]" \
  ":Command:_command_names -e"
EOF
)" "$completion_dir/_mycli_cliprun"

cp "$functions_file" "$installation_dir"

# === Update .zshrc safely ===
if ! grep -q "source $functions_file" "$HOME/.zshrc"; then
  echo "
# mycli setup" >> "$HOME/.zshrc"
  echo "source $functions_file" >> "$HOME/.zshrc"
  echo "fpath=($completion_dir \$fpath)" >> "$HOME/.zshrc"
  echo "autoload -Uz compinit && compinit" >> "$HOME/.zshrc"
  echo "✅ Added mycli setup to .zshrc"
else
  echo "ℹ️ mycli already sourced in .zshrc"
fi

# 🔄 Refresh Zsh completion system
echo "🔄 Refreshing Zsh completion system..."
rm -fr ~/.zcompdump*
autoload -Uz compinit
compinit

echo "🎉 Installation complete! Type 'mycli <TAB><TAB>' to explore your new CLI toolkit."
