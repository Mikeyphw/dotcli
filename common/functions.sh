# Detect Termux environment
is_termux() {
  [[ "$PREFIX" == "/data/data/com.termux/files/usr" ]]
}

# 🗜️ Compress PDF using Ghostscript
compress_pdf() {
  if [[ "$1" == "--help" ]]; then
    echo "Compress a PDF using Ghostscript and save to ~/Documents/PDF"
    return 0
  fi
  local input_pdf="$1"
  local output_dir="$HOME/Documents/PDF"
  local filename output_pdf old_size_bytes new_size_bytes saved_bytes

  human_readable() {
    local size=$1
    local units=("B" "KB" "MB" "GB" "TB")
    local unit_index=0
    while (( size >= 1024 && unit_index < 4 )); do
      size=$((size / 1024))
      ((unit_index++))
    done
    echo "${size}${units[$unit_index]}"
  }

  if [[ $# -ne 1 ]]; then
    echo -e "\033[1;31mUsage: compress_pdf input.pdf\033[0m"
    return 1
  fi

  if [[ ! -f "$input_pdf" ]]; then
    echo -e "\033[1;31mError: File '$input_pdf' not found.\033[0m"
    return 1
  fi

  mkdir -p "$output_dir"
  filename=$(basename "$input_pdf")
  output_pdf="$output_dir/$filename"

  old_size_bytes=$(stat -c%s "$input_pdf")
  old_size_hr=$(human_readable $old_size_bytes)

  gs -sDEVICE=pdfwrite -dCompatibilityLevel=1.4 -dPDFSETTINGS=/ebook \
     -dNOPAUSE -dQUIET -dBATCH -sOutputFile="$output_pdf" "$input_pdf"

  if [[ $? -eq 0 ]]; then
    echo -e "\033[1;36mCompressed PDF saved to:\033[0m \033[1;37m$output_pdf\033[0m"
    new_size_bytes=$(stat -c%s "$output_pdf")
    new_size_hr=$(human_readable $new_size_bytes)
    saved_bytes=$((old_size_bytes - new_size_bytes))
    saved_hr=$(human_readable $saved_bytes)

    echo
    echo -e "\033[1;33mOld Size:    \033[1;32m$old_size_hr ($old_size_bytes bytes)\033[0m"
    echo -e "\033[1;33mNew Size:    \033[1;32m$new_size_hr ($new_size_bytes bytes)\033[0m"
    if (( saved_bytes > 0 )); then
      echo -e "\033[1;33mSaved Size:  \033[1;32m$saved_hr ($saved_bytes bytes)\033[0m"
    else
      echo -e "\033[1;33mSaved Size:  \033[1;31mNo size reduction\033[0m"
    fi
  else
    echo -e "\033[1;31mError: Ghostscript command failed.\033[0m"
    return 1
  fi
}

# 🗂️ Backup file or directory
mkbk() {
  if [[ "$1" == "--help" ]]; then
    echo "Create a .bak backup of a file or directory"
    return 0
  fi
  local INPUT_PATH="$1"
  local BACKUP_PATH="${INPUT_PATH}.bak"

  if [[ $# -ne 1 ]]; then
    echo "Usage: backup_path <file_or_directory_path>"
    return 1
  fi

  if [[ ! -e "$INPUT_PATH" ]]; then
    echo "Error: The specified path does not exist."
    return 1
  fi

  [[ -e "$BACKUP_PATH" ]] && echo "Warning: Backup already exists. Overwriting..."

  cp -r "$INPUT_PATH" "$BACKUP_PATH" && \
    echo "Backup created successfully: $BACKUP_PATH" || \
    echo "Error: Failed to create backup."
}


# 🔄 Rename or copy with undo
renamr() {
  if [[ "$1" == "--help" ]]; then
    echo "Rename or copy a file with undo support"
    return 0
  fi
  local TMPFILE="${TMPDIR:-/tmp}/renamr_last_op"
  local COPY_MODE=false
  local UNDO_MODE=false

  usage() {
    echo "Usage: renamr [-c|--copy] [-u|--undo] <source> <new_name>"
    return 1
  }

  while [[ "$1" == -* ]]; do
    case "$1" in
      -c|--copy) COPY_MODE=true; shift ;;
      -u|--undo) UNDO_MODE=true; shift ;;
      *) usage; return 1 ;;
    esac
  done

  if $UNDO_MODE; then
    if [[ ! -f "$TMPFILE" ]]; then
      echo "No operation to undo."
      return 1
    fi
    read -r ACTION SRC DST < "$TMPFILE"
    if [[ "$ACTION" == "mv" ]]; then
      mv "$DST" "$SRC" && echo "Undo successful: renamed back to '$SRC'"
    elif [[ "$ACTION" == "cp" ]]; then
      rm -rf "$DST" && echo "Undo successful: deleted copied '$DST'"
    else
      echo "Unknown action in undo file."
      return 2
    fi
    rm -f "$TMPFILE"
    return 0
  fi

  if [[ $# -ne 2 ]]; then usage; return 1; fi

  local SOURCE="$1"
  local NEW_NAME="$2"
  local DIR="$(dirname "$SOURCE")"
  local DEST="$DIR/$NEW_NAME"

  if [[ -e "$DEST" ]]; then
    echo "Warning: '$DEST' already exists."
    read "CONFIRM?Do you want to overwrite it? [y/N]: "
    [[ "$CONFIRM" != [yY] ]] && echo "Operation cancelled." && return 0
  fi

  if $COPY_MODE; then
    [[ -f "$SOURCE" ]] && cp "$SOURCE" "$DEST"
    [[ -d "$SOURCE" ]] && cp -r "$SOURCE" "$DEST"
    echo "cp '$SOURCE' '$DEST'" > "$TMPFILE"
    echo "Copied to: $DEST"
  else
    mv "$SOURCE" "$DEST"
    echo "mv '$SOURCE' '$DEST'" > "$TMPFILE"
    echo "Renamed to: $DEST"
  fi
}

# 📋 Run command and copy output to clipboard
cliprun() {
  if [[ "$1" == "--help" ]]; then
    echo "Run a command and copy its output to clipboard (with optional append)"
    return 0
  fi
  local append=false
  local cmd=""

  usage() {
    echo "Usage: cliprun [-a|--append] '<command>'"
    echo "  -a, --append   Append output to current clipboard content"
    return 1
  }

  while [[ $# -gt 0 ]]; do
    case "$1" in
      -a|--append) append=true; shift ;;
      -*)
        echo "Unknown option: $1"
        usage
        return 1
        ;;
      *) cmd="$cmd $1"; shift ;;
    esac
  done

  if [[ -z "$cmd" ]]; then
    usage
    return 1
  fi

  local new_output current_clip combined_output
  new_output=$(eval "$cmd" 2>&1)

  if $append; then
    if is_termux; then
      current_clip=$(termux-clipboard-get)
    else
      current_clip=$(xclip -selection clipboard -o 2>/dev/null || echo "")
    fi
    combined_output="${current_clip}"$'\n'"${new_output}"
  else
    combined_output="${new_output}"
  fi

  if is_termux; then
    echo "$combined_output" | termux-clipboard-set
  else
    echo "$combined_output" | xclip -selection clipboard
  fi

  echo "Output ${append:+appended to} clipboard"
}

nanox() {
  if [[ "$1" == "--help" ]]; then
    echo "Open one or more files in nano and make them executable"
    return 0
  fi

  if [[ $# -lt 1 ]]; then
    echo "Usage: nanox <file1> [file2 ...]"
    return 1
  fi

  for file in "$@"; do
    touch "$file"
    nano -mlc "$file"
    if [[ -s "$file" ]]; then
      chmod +x "$file"
      echo "✅ Made executable: $file"
    else
      echo "⚠️ Edit canceled or file is empty: $file"
    fi
  done
}

rplc() {
  if [[ "$1" == "--help" ]]; then
    echo "Delete a file and reopen it in nano"
    return 0
  fi

  local file="$1"

  if [[ -z "$file" ]]; then
    echo "Usage: delnanox <file>"
    return 1
  fi

  if [[ -e "$file" ]]; then
    rm -f "$file" && echo "🗑️ Deleted: $file"
  else
    echo "⚠️ File does not exist: $file"
  fi

  nanox "$file"
}

# 🧠 Autocompletion with descriptions
_comp_compress_pdf() {
  _arguments ':PDF file:_files -g "*.pdf"'
}
compdef _comp_compress_pdf compress_pdf

_comp_backup_path() {
  _arguments ':File or directory to back up:_files'
}
compdef _comp_backup_path backup_path

_comp_edit_exec() {
  _arguments ':File to edit and make executable:_files'
}
compdef _comp_edit_exec edit_exec

_comp_renamr() {
  _arguments \
    '-c[Copy instead of rename]' \
    '-u[Undo last operation]' \
    '--help[Show description of renamr]' \
    ':Source file:_files' \
    ':New name:_files'
}
compdef _comp_renamr renamr

_comp_cliprun() {
  _arguments \
    '-a[Append output to clipboard]' \
    '--help[Show description of cliprun]' \
    ':Command to run:'
}
compdef _comp_cliprun cliprun
