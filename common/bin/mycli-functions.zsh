# === mycli Functions ===

compress_pdf() {
  [[ "$1" == "--help" ]] && {
    echo "Usage: compress_pdf [file.pdf]"
    echo "Compress a PDF using Ghostscript and save to ~/Documents/PDF"
    return 0
  }
  local input_pdf="${1:-$(find . -type f -name '*.pdf' | fzf --prompt='Select PDF to compress: ')}"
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
    echo "Create a .bak backup of a file or directory"
    return 0
  }
  local input="${1:-$(fzf --prompt='Select file or directory to back up: ')}"
  [[ -z "$input" || ! -e "$input" ]] && echo "❌ Invalid path." && return 1
  local backup="${input}.bak"
  [[ -e "$backup" ]] && echo "⚠️ Backup already exists. Overwriting..."
  cp -r "$input" "$backup" && echo "✅ Backup created: $backup" || echo "❌ Backup failed."
}

nanox() {
  [[ "$1" == "--help" ]] && {
    echo "Usage: nanox [file1 file2 ...]"
    echo "Open files in nano and make them executable"
    return 0
  }
  local files=("${@}")
  (( $# == 0 )) && files=("${(@f)$(fzf --multi --prompt='Select files to edit: ')}")
  for file in "${files[@]}"; do
    touch "$file"
    nano -mlc "$file"
    [[ -s "$file" ]] && chmod +x "$file" && echo "✅ Made executable: $file" || echo "⚠️ File is empty or unchanged: $file"
  done
}

rplc() {
  [[ "$1" == "--help" ]] && {
    echo "Usage: rplc [file]"
    echo "Delete a file and reopen it in nano"
    return 0
  }
  local file="${1:-$(fzf --prompt='Select file to replace: ')}"
  [[ -z "$file" ]] && echo "❌ No file selected." && return 1
  [[ -e "$file" ]] && rm -f "$file" && echo "🗑️ Deleted: $file"
  nanox "$file"
}

cliprun() {
  [[ "$1" == "--help" ]] && {
    echo "Usage: cliprun [-a|--append] '<command>'"
    echo "Run a command and copy its output to clipboard"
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
  [[ -z "$cmd" ]] && cmd="$(fzf --prompt='Type or select command to run: ' --preview='echo {}')"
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
