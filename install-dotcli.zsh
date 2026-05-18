#!/usr/bin/env zsh

set -euo pipefail

SCRIPT_DIR=${0:A:h}
INSTALL_MODE=${DOTCLI_INSTALL_MODE:-editable}

if command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="$(command -v python3)"
elif command -v python >/dev/null 2>&1; then
  PYTHON_BIN="$(command -v python)"
else
  print -u2 -- "Python was not found in PATH."
  exit 1
fi

if ! "$PYTHON_BIN" -m pip --version >/dev/null 2>&1; then
  print -u2 -- "pip is not available for $PYTHON_BIN"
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
print -- "  $PYTHON_BIN -m pip"
"$PYTHON_BIN" -m pip install --user "rich>=10.0.0" "ruamel.yaml>=0.18.0" "json5>=0.9.0"

print -- "Installing dotcli from:"
print -- "  $SCRIPT_DIR"
"$PYTHON_BIN" -m pip install "${module_args[@]}"

user_base=$("$PYTHON_BIN" -m site --user-base)
bin_dir="$user_base/bin"
dotcli_path="$bin_dir/dotcli"
manpage_source="$SCRIPT_DIR/man/dotcli.1"
man_dir="$user_base/share/man/man1"
manpage_target="$man_dir/dotcli.1"

if [[ ! -f "$manpage_source" ]]; then
  print -u2 -- "dotcli manpage source was not found at: $manpage_source"
  exit 1
fi

mkdir -p "$man_dir"
cp "$manpage_source" "$manpage_target"

print
print -- "Install complete."
print -- "Python: $PYTHON_BIN"
print -- "pip: $PYTHON_BIN -m pip"
print -- "Mode: $INSTALL_MODE"
print -- "User bin: $bin_dir"
print -- "dotcli path: $dotcli_path"
print -- "Manpage: $manpage_target"
print -- "Verify with: $dotcli_path --help"
