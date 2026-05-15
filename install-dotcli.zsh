#!/usr/bin/env zsh

set -euo pipefail

SCRIPT_DIR=${0:A:h}
PYTHON_BIN=${PYTHON_BIN:-/home/mike/.local/share/mise/installs/python/3.13.13/bin/python}
PIP_BIN=${PIP_BIN:-/home/mike/.local/share/mise/installs/python/latest/bin/pip}
INSTALL_MODE=${DOTCLI_INSTALL_MODE:-editable}

if [[ ! -x "$PYTHON_BIN" ]]; then
  print -u2 -- "Python executable not found: $PYTHON_BIN"
  exit 1
fi

if [[ ! -x "$PIP_BIN" ]]; then
  print -u2 -- "pip executable not found: $PIP_BIN"
  exit 1
fi

case "$INSTALL_MODE" in
  editable)
    module_args=(--user -e "$SCRIPT_DIR")
    ;;
  regular)
    module_args=(--user "$SCRIPT_DIR")
    ;;
  *)
    print -u2 -- "Unsupported DOTCLI_INSTALL_MODE: $INSTALL_MODE"
    print -u2 -- "Expected 'editable' or 'regular'."
    exit 1
    ;;
esac

print -- "Installing runtime dependencies with:"
print -- "  $PIP_BIN"
"$PIP_BIN" install --user "rich>=10.0.0" "ruamel.yaml>=0.18.0" "json5>=0.9.0"

print -- "Installing dotcli from:"
print -- "  $SCRIPT_DIR"
"$PIP_BIN" install "${module_args[@]}"

user_base=$("$PYTHON_BIN" -m site --user-base)
bin_dir="$user_base/bin"
dotcli_path="$bin_dir/dotcli"

print
print -- "Install complete."
print -- "Python: $PYTHON_BIN"
print -- "pip: $PIP_BIN"
print -- "Mode: $INSTALL_MODE"
print -- "User bin: $bin_dir"
print -- "dotcli path: $dotcli_path"
print -- "Verify with: $dotcli_path --help"
