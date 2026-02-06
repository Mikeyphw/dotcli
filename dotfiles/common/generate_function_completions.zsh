#!/usr/bin/env zsh

# 📁 Paths
local script_dir="${0:A:h}"
local source_file="$script_dir/sourcing/d.functions.sh"
local completion_dir="$script_dir/completions"
mkdir -p "$completion_dir"

# 🔁 Helper to write completion files
write_completion() {
  local name="$1"
  local content="$2"
  echo "$content" > "$completion_dir/_$name"
}

# 🧩 Extract subcommands from mycli dispatcher
local subcommands=("${(@f)$(grep -E '^\s+compress_pdf|^\s+mkbk|^\s+nanox|^\s+rplc|^\s+cliprun' "$source_file" | awk '{print $1}' | sed 's/_.*//g' | sort -u)}")

# 🧭 Dispatcher
dispatcher="#compdef mycli\n\n_arguments \\
  \"1:Subcommand:(${(j: :)subcommands})\" \\
  \"*::Arguments:->args\"\n\ncase \$words[1] in"
for cmd in $subcommands; do
  dispatcher+="\n  $cmd) _mycli_$cmd ;;"
done
dispatcher+="\n  help) _message \"Displays help for mycli subcommands\" ;;\nesac"

write_completion "mycli" "$dispatcher"

# 🧠 Generate subcommand completions
for cmd in $subcommands; do
  local flags=()
  local args='":Argument:_files"'

  case "$cmd" in
    compress)
      flags+=("--help[Show help message]")
      args='":PDF file:_files -g *.pdf"'
      ;;
    backup)
      flags+=("--help[Show help message]" "--restore[Restore from backup]" "--undo[Remove backup]")
      args='":File or directory:_files"'
      ;;
    edit)
      flags+=("--help[Show help message]" "--undo[Restore previous version]")
      args='":Files to edit:_files -g *.sh"'
      ;;
    replace)
      flags+=("--help[Show help message]" "--undo[Restore deleted file]")
      args='":File to delete and reopen:_files"'
      ;;
    cliprun)
      flags+=("--help[Show help message]" "-a[Append output to clipboard]" "--append[Append output to clipboard]")
      args='":Command:_command_names -e"'
      ;;
  esac

  local completion="#compdef mycli $cmd\n\n_arguments \\\n  ${(j: \\\n  :)flags} \\\n  $args"
  write_completion "mycli_$cmd" "$completion"
done

# 🔄 Refresh Zsh completion system
rm -f ~/.zcompdump*
autoload -Uz compinit
compinit

echo "✅ mycli completions generated for: ${(j:, :)subcommands}"
