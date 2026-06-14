#!/usr/bin/env zsh

set -euo pipefail

SCRIPT_DIR=${0:A:h}
VENV_DIR="$SCRIPT_DIR/.venv"
VENV_PYTHON="$VENV_DIR/bin/python"
INSTALL_MODE=${DOTCLI_INSTALL_MODE:-editable}

if command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="$(command -v python3)"
elif command -v python >/dev/null 2>&1; then
  PYTHON_BIN="$(command -v python)"
else
  print -u2 -- "Python was not found in PATH."
  exit 1
fi

venv_is_valid() {
  [[ -x "$VENV_PYTHON" ]] || return 1
  "$VENV_PYTHON" -c 'import sys; raise SystemExit(0 if sys.prefix != sys.base_prefix else 1)' >/dev/null 2>&1
}

if ! venv_is_valid; then
  if [[ -e "$VENV_DIR" ]]; then
    print -- "Repairing virtual environment at:"
    print -- "  $VENV_DIR"
    "$PYTHON_BIN" -m venv --clear "$VENV_DIR"
  else
    print -- "Creating virtual environment at:"
    print -- "  $VENV_DIR"
    "$PYTHON_BIN" -m venv "$VENV_DIR"
  fi
fi

if ! "$VENV_PYTHON" -m pip --version >/dev/null 2>&1; then
  print -u2 -- "pip is not available for $VENV_PYTHON"
  exit 1
fi

case "$INSTALL_MODE" in
  editable)
    module_args=(-e "$SCRIPT_DIR")
    ;;
  regular)
    module_args=("$SCRIPT_DIR")
    ;;
  *)
    print -u2 -- "Unsupported DOTCLI_INSTALL_MODE: $INSTALL_MODE"
    print -u2 -- "Expected 'editable' or 'regular'."
    exit 1
    ;;
esac

print -- "Installing runtime dependencies with:"
print -- "  $VENV_PYTHON -m pip"
"$VENV_PYTHON" -m pip install "rich>=10.0.0" "ruamel.yaml>=0.18.0" "json5>=0.9.0"

print -- "Installing dotcli from:"
print -- "  $SCRIPT_DIR"
print -- "Into virtualenv:"
print -- "  $VENV_DIR"
"$VENV_PYTHON" -m pip install "${module_args[@]}"

bin_dir="$VENV_DIR/bin"
dotcli_path="$bin_dir/dotcli"
dotcli_web_path="$bin_dir/dotcli-web"
local_bin_dir="$HOME/.local/bin"
local_dotcli_path="$local_bin_dir/dotcli"
local_dotcli_web_path="$local_bin_dir/dotcli-web"
manpage_source="$SCRIPT_DIR/man/dotcli.1"
man_dir="$VENV_DIR/share/man/man1"
manpage_target="$man_dir/dotcli.1"

if [[ ! -f "$manpage_source" ]]; then
  print -u2 -- "dotcli manpage source was not found at: $manpage_source"
  exit 1
fi

mkdir -p "$man_dir"
cp "$manpage_source" "$manpage_target"
mkdir -p "$local_bin_dir"
ln -sfn "$dotcli_path" "$local_dotcli_path"
ln -sfn "$dotcli_web_path" "$local_dotcli_web_path"

print
print -- "Install complete."
print -- "Python: $VENV_PYTHON"
print -- "pip: $VENV_PYTHON -m pip"
print -- "Mode: $INSTALL_MODE"
print -- "Venv dir: $VENV_DIR"
print -- "Venv bin: $bin_dir"
print -- "dotcli path: $dotcli_path"
print -- "dotcli on PATH: $local_dotcli_path"
print -- "dotcli-web on PATH: $local_dotcli_web_path"
print -- "Manpage: $manpage_target"
print -- "Verify with: $dotcli_path --help"
