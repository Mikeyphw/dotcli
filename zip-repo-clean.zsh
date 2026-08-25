#!/usr/bin/env zsh

set -euo pipefail

if ! command -v zip >/dev/null 2>&1; then
  print -u2 -- "zip is required but was not found in PATH."
  exit 1
fi

repo_root="${0:A:h}"
repo_name="${repo_root:t}"
timestamp="$(date +%Y%m%d-%H%M%S)"
output_path="${repo_root}/${repo_name}-${timestamp}.zip"
list_only=0

usage() {
  cat <<'EOF'
Usage: zip-repo-clean.zsh [-o output.zip] [--list]

Create a zip archive of the current repo working tree while excluding:
- git metadata
- Python/test/build cache and artifact files
- backup/archive junk
- any files inside any bin/ directory

Options:
  -o, --output PATH  Write the archive to PATH
      --list         Print the files that would be archived, without creating a zip
  -h, --help         Show this help
EOF
}

while (( $# > 0 )); do
  case "$1" in
    -o|--output)
      (( $# >= 2 )) || { print -u2 -- "Missing value for $1"; exit 2; }
      output_path="$2"
      shift 2
      ;;
    --list)
      list_only=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      print -u2 -- "Unknown argument: $1"
      usage
      exit 2
      ;;
  esac
done

tmp_list="$(mktemp)"
cleanup() {
  rm -f "$tmp_list"
}
trap cleanup EXIT

cd "$repo_root"

find . \
  -path './.git' -prune -o \
  -path './.pytest_cache' -prune -o \
  -path './.mypy_cache' -prune -o \
  -path './.ruff_cache' -prune -o \
  -path './.pyre' -prune -o \
  -path './.hypothesis' -prune -o \
  -path './.tox' -prune -o \
  -path './.nox' -prune -o \
  -path './build' -prune -o \
  -path './dist' -prune -o \
  -path './site' -prune -o \
  -path './htmlcov' -prune -o \
  -path './.eggs' -prune -o \
  -path './dotcli.egg-info' -prune -o \
  -path '*/__pycache__' -prune -o \
  -path '*/bin' -prune -o \
  -type f \
  ! -name '*.pyc' \
  ! -name '*.pyo' \
  ! -name '.coverage' \
  ! -name '.coverage.*' \
  ! -name 'coverage.xml' \
  ! -name '*.bak' \
  ! -name '*.orig' \
  ! -name '*.rej' \
  ! -name '*.tmp' \
  ! -name '*.swp' \
  ! -name '*.zip' \
  ! -name '.DS_Store' \
  -print | sed 's#^\./##' | sort > "$tmp_list"

if [[ ! -s "$tmp_list" ]]; then
  print -u2 -- "No files matched for archiving."
  exit 1
fi

if (( list_only )); then
  cat "$tmp_list"
  exit 0
fi

mkdir -p "${output_path:h}"
stage_path="$(mktemp "${output_path:h}/.${output_path:t}.XXXXXX")"
rm -f "$stage_path"
cleanup_stage() { rm -f "$stage_path"; }
trap 'cleanup_stage; cleanup' EXIT
zip -q "$stage_path" -@ < "$tmp_list"
unzip -tq "$stage_path" >/dev/null
mv -f -- "$stage_path" "$output_path"
trap cleanup EXIT
print -r -- "Created ${output_path}"
