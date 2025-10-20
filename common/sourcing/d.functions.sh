# === mycli CLI Functions ===

compress_pdf() {
  [[ "$1" == "--help" ]] && {
    echo "Usage: compress_pdf [file.pdf]"
    echo "Compress a PDF using Ghostscript and save to ~/Documents/PDF"
    return 0
  }
  local input_pdf="${1:-$(find . -name "*.pdf" | fzf --prompt="Select PDF to compress: ")}"
  [[ -z "$input_pdf" || ! -f "$input_pdf" ]] && echo "❌ No valid PDF selected." && return 1
  local output_dir="$HOME/Documents/PDF"
  mkdir -p "$output_dir"
  local filename="${input_pdf:t}"
  local output_pdf="$output_dir/$filename"
  local old_size_bytes new_size_bytes saved_bytes
  local human_readable() {
    local size=$1 units=(B KB MB GB TB) i=0
    while (( size >= 1024 && i < 4 )); do
      size=$((size / 1024))
      ((i++))
    done
    echo "${size}${units[i]}"
  }
  old_size_bytes=$(stat -c%s "$input_pdf")
  gs -sDEVICE=pdfwrite -dCompatibilityLevel=1.4 -dPDFSETTINGS=/ebook \
     -dNOPAUSE -dQUIET -dBATCH -sOutputFile="$output_pdf" "$input_pdf"
  if [[ $? -eq 0 ]]; then
    new_size_bytes=$(stat -c%s "$output_pdf")
    saved_bytes=$((old_size_bytes - new_size_bytes))
    echo "✅ Compressed PDF saved to: $output_pdf"
    echo "📦 Old: $(human_readable $old_size_bytes) → New: $(human_readable $new_size_bytes)"
    (( saved_bytes > 0 )) && echo "💾 Saved: $(human_readable $saved_bytes)" || echo "⚠️ No size reduction"
  else
    echo "❌ Compression failed."
    return 1
  fi
}

mkbk() {
  [[ "$1" == "--help" ]] && {
    echo "Usage: mkbk [file_or_directory]"
    echo "       mkbk --restore [file_or_directory.bak]"
    echo "       mkbk --undo [file_or_directory]"
    return 0
  }

  if [[ "$1" == "--restore" ]]; then
    local backup="${2:-$(find . -name "*.bak" | fzf --prompt="Select backup to restore: ")}"
    [[ -z "$backup" || ! -e "$backup" ]] && echo "❌ Invalid backup path." && return 1
    local original="${backup%.bak}"
    [[ -e "$original" ]] && echo "⚠️ Original already exists. Overwriting..."
    cp -r "$backup" "$original" && echo "✅ Restored: $original" || echo "❌ Restore failed."
    return 0
  fi

  if [[ "$1" == "--undo" ]]; then
    local original="${2:-$(find . -name "*.bak" | sed "s/\.bak$//" | fzf --prompt="Select original to undo backup: ")}"
    local backup="${original}.bak"
    [[ -e "$backup" ]] && rm -r "$backup" && echo "🗑️ Removed backup: $backup" || echo "❌ No backup found for: $original"
    return 0
  fi

  local input="${1:-$(fzf --prompt="Select file or directory to back up: ")}"
  [[ -z "$input" || ! -e "$input" ]] && echo "❌ Invalid path." && return 1
  local backup="${input}.bak"
  [[ -e "$backup" ]] && echo "⚠️ Backup already exists. Overwriting..."
  cp -r "$input" "$backup" && echo "✅ Backup created: $backup" || echo "❌ Backup failed."
}

nanox() {
  [[ "$1" == "--help" ]] && {
    echo "Usage: nanox [options] [file1 file2 ...]"
    echo "       nanox --undo [file]"
    echo "Options: -n, --no-backup  Skip creating backup"
    return 0
  }

  if [[ "$1" == "--undo" ]]; then
    local file="${2:-$(find . -name "*.nanox.bak" | fzf --prompt="Select file to restore: ")}"
    [[ -z "$file" || ! -e "$file" ]] && echo "❌ No backup found." && return 1
    local original="${file%.nanox.bak}"
    mv "$file" "$original" && echo "✅ Restored: $original" || echo "❌ Restore failed."
    return 0
  fi

  local no_backup=false
  if [[ "$1" == "--no-backup" ]] || [[ "$1" == "-n" ]]; then
    no_backup=true
    shift
  fi

  local files=("${@}")
  (( $# == 0 )) && files=("${(@f)$(fzf --multi --prompt="Select files to edit: ")}")
  local editor="nano"
  command -v micro >/dev/null && editor="micro"
  for file in "${files[@]}"; do
    if ! $no_backup && [[ -e "$file" ]]; then
      cp "$file" "${file}.nanox.bak"
    fi
    touch "$file"
    if [[ "$editor" == "micro" ]]; then
      micro "$file"
    else
      nano -mlc "$file"
    fi
    [[ -s "$file" ]] && chmod +x "$file" && echo "✅ Made executable: $file" || echo "⚠️ File is empty or unchanged: $file"
  done
}

rplc() {
  [[ "$1" == "--help" ]] && {
    echo "Usage: rplc [options] [file]"
    echo "       rplc --undo [file]"
    echo "Options: -n, --no-backup  Skip creating backup"
    return 0
  }

  if [[ "$1" == "--undo" ]]; then
    local file="${2:-$(find . -name "*.rplc.bak" | fzf --prompt="Select file to restore: ")}"
    [[ -z "$file" || ! -e "$file" ]] && echo "❌ No backup found." && return 1
    local original="${file%.rplc.bak}"
    mv "$file" "$original" && echo "✅ Restored: $original" || echo "❌ Restore failed."
    return 0
  fi

  local no_backup=false
  if [[ "$1" == "--no-backup" ]] || [[ "$1" == "-n" ]]; then
    no_backup=true
    shift
  fi

  local file="${1:-$(fzf --prompt="Select file to replace: ")}"
  [[ -z "$file" ]] && echo "❌ No file selected." && return 1
  if ! $no_backup && [[ -e "$file" ]]; then
    cp "$file" "${file}.rplc.bak"
  fi
  [[ -e "$file" ]] && rm -f "$file" && echo "🗑️ Deleted: $file"
  nanox "$file"
}

cliprun() {
  [[ "$1" == "--help" ]] && {
    echo "Usage: cliprun [-a|--append] '<command>'"
    return 0
  }
  local append=false cmd=""
  while (( $# > 0 )); do
    case "$1" in
      -a|--append) append=true ;;
      *) cmd+="$1 " ;;
    esac
    shift
  done
  [[ -z "$cmd" ]] && cmd="$(fzf --prompt="Type or select command to run: " --preview="echo {}")"
  [[ -z "$cmd" ]] && echo "❌ No command provided." && return 1
  local output="$(eval "$cmd" 2>&1)"
  local clipboard=""
  if $append; then
    clipboard="$(command -v termux-clipboard-get >/dev/null && termux-clipboard-get || xclip -selection clipboard -o 2>/dev/null)"
    output="${clipboard}"$'\n'"${output}"
  fi
  if command -v termux-clipboard-set >/dev/null; then
    echo "$output" | termux-clipboard-set
  else
    echo "$output" | xclip -selection clipboard
  fi
  echo "📋 Output copied to clipboard"
}

mycli() {
  local cmd="$1"; shift
  case "$cmd" in
    compress) compress_pdf "$@" ;;
    backup) mkbk "$@" ;;
    edit) nanox "$@" ;;
    replace) rplc "$@" ;;
    cliprun) cliprun "$@" ;;
    help|"")
      echo "Usage: mycli <subcommand> [options]"
      echo "Subcommands: compress, backup, edit, replace, cliprun, help"
      ;;
    *) echo "❌ Unknown subcommand: $cmd"; return 1 ;;
  esac
}
tmx () {
        [[ -z "$1" ]] && {
                echo "Usage: tm <session>"
                SESSIONS=$(tmux ls -F "* #{session_name}" 2>/dev/null)
                if [[ -n $SESSIONS ]]
                then
                        echo "Active tmux sessions:"
                        echo "$SESSIONS"
                else
                        echo "No tmux server running"
                fi
                return
        }
        if [[ -n "$TMUX" ]]
        then
                change="switch-client"
        else
                change="attach-session"
        fi
        $(tmux has -t="$1" 2> /dev/null)
        TMUX_SESSION_EXIST_CHECK="$?"
        if [[ "$TMUX_SESSION_EXIST_CHECK" != 0 ]]
        then
                tmux new -d -s "$1"
        fi
        tmux -u $change -t "$1"
}
