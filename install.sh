#!/usr/bin/env bash
set -u
set -o pipefail

APP_NAME="${APP_NAME:-dotcli}"
MODULE_NAME="${MODULE_NAME:-dotcli}"
DISPLAY_NAME="${DISPLAY_NAME:-DotCLI}"
PRIMARY_COMMAND="${PRIMARY_COMMAND:-dotcli}"
PRIMARY_MODULE="${PRIMARY_MODULE:-dotcli}"
ALT_COMMANDS_DEFAULT=("dotcli-web")
ALT_COMMAND_MODULES_DEFAULT=("dotcli.web.server")
PYPROJECT_PATH="${PYPROJECT_PATH:-pyproject.toml}"
MANPAGE_SOURCE="${MANPAGE_SOURCE:-man/dotcli.1}"

TERMUX_PYDANTIC_EXTRA_INDEX_URL="${TERMUX_PYDANTIC_EXTRA_INDEX_URL:-https://eutalix.github.io/android-pydantic-core/}"
TERMUX_WEB_PACKAGES_DEFAULT=(
  "pydantic==2.12.5"
  "pydantic-core==2.41.5"
  "fastapi>=0.110,<1.0"
  "uvicorn>=0.29,<1.0"
  "jinja2>=3.1,<4.0"
  "python-multipart>=0.0.9,<1.0"
)

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

IS_TERMUX=0
if [[ -n "${TERMUX_VERSION:-}" || "${PREFIX:-}" == *"/com.termux/"* || "${PREFIX:-}" == "/data/data/com.termux/files/usr" ]]; then
  IS_TERMUX=1
fi

DEFAULT_VENV_DIR="${HOME}/.local/share/${APP_NAME}/venv"
if [[ "$IS_TERMUX" -eq 1 && -n "${PREFIX:-}" ]]; then
  DEFAULT_SHIM_DIR="${PREFIX}/bin"
else
  DEFAULT_SHIM_DIR="${HOME}/.local/bin"
fi

select_default_python() {
  if [[ -n "${PYTHON:-}" ]]; then
    printf '%s\n' "$PYTHON"
    return
  fi
  if command -v python3 >/dev/null 2>&1; then
    command -v python3
    return
  fi
  if command -v python >/dev/null 2>&1; then
    command -v python
    return
  fi
  printf '%s\n' "python3"
}

if [[ -n "${ALT_COMMANDS:-}" ]]; then
  read -r -a ALT_COMMANDS_ARRAY <<< "${ALT_COMMANDS}"
else
  ALT_COMMANDS_ARRAY=("${ALT_COMMANDS_DEFAULT[@]}")
fi

if [[ -n "${ALT_COMMAND_MODULES:-}" ]]; then
  read -r -a ALT_COMMAND_MODULES_ARRAY <<< "${ALT_COMMAND_MODULES}"
else
  ALT_COMMAND_MODULES_ARRAY=("${ALT_COMMAND_MODULES_DEFAULT[@]}")
fi

VENV_DIR="$DEFAULT_VENV_DIR"
SHIM_DIR="$DEFAULT_SHIM_DIR"
WITH_WEB=0
WITH_DEV=0
EDITABLE=0
FORCE=0
MODIFY_SHELL=1
UNINSTALL=0
YES=0
PYTHON_BIN="$(select_default_python)"

if [[ -n "${TERMUX_WEB_PACKAGES:-}" ]]; then
  read -r -a TERMUX_WEB_PACKAGES_ARRAY <<< "${TERMUX_WEB_PACKAGES}"
else
  TERMUX_WEB_PACKAGES_ARRAY=("${TERMUX_WEB_PACKAGES_DEFAULT[@]}")
fi

supports_color() {
  [[ -t 1 ]] || return 1
  [[ "${NO_COLOR:-}" != "1" ]] || return 1
  [[ "${TERM:-}" != "dumb" ]] || return 1
}

if supports_color; then
  C_RESET=$'\033[0m'
  C_BOLD=$'\033[1m'
  C_DIM=$'\033[2m'
  C_BLUE=$'\033[38;5;39m'
  C_CYAN=$'\033[38;5;45m'
  C_GREEN=$'\033[38;5;42m'
  C_YELLOW=$'\033[38;5;220m'
  C_RED=$'\033[38;5;196m'
  C_MAGENTA=$'\033[38;5;171m'
else
  C_RESET=''; C_BOLD=''; C_DIM=''; C_BLUE=''; C_CYAN=''; C_GREEN=''; C_YELLOW=''; C_RED=''; C_MAGENTA=''
fi

STEP=0

ui_rule() { printf '%s\n' "${C_DIM}────────────────────────────────────────────────────────${C_RESET}"; }
ui_title() {
  printf '\n%s%s%s\n' "${C_BOLD}${C_CYAN}" "$1" "${C_RESET}"
  ui_rule
}
ui_step() {
  STEP=$((STEP + 1))
  printf '%s[%02d]%s %s\n' "${C_BLUE}${C_BOLD}" "$STEP" "${C_RESET}" "$1"
}
ui_ok() { printf '%s✔%s %s\n' "${C_GREEN}${C_BOLD}" "${C_RESET}" "$1"; }
ui_warn() { printf '%s▲%s %s\n' "${C_YELLOW}${C_BOLD}" "${C_RESET}" "$1" >&2; }
ui_err() { printf '%s✖%s %s\n' "${C_RED}${C_BOLD}" "${C_RESET}" "$1" >&2; }
ui_note() { printf '%s•%s %s\n' "${C_MAGENTA}" "${C_RESET}" "$1"; }

on_error() {
  local exit_code=$?
  ui_err "Installer failed on line ${BASH_LINENO[0]} while running: ${BASH_COMMAND}"
  show_termux_hint
  exit "$exit_code"
}
trap on_error ERR

usage() {
  cat <<USAGE
${DISPLAY_NAME} installer

Usage:
  ./install.sh [options]

Options:
  --with-web             Install web dependencies
  --dev                  Install development dependencies
  --all-extras           Install web + development dependencies
  --editable, -e         Install the project in editable mode (default)
  --venv-dir PATH        Virtual environment path
  --shim-dir PATH        Directory for command shims
  --python PATH          Python interpreter to use
  --yes, -y              Non-interactive mode
  --force                Recreate the virtual environment
  --no-modify-shell      Do not edit shell rc files
  --uninstall            Remove shims and default venv
  -h, --help             Show help

Template variables:
  APP_NAME, MODULE_NAME, DISPLAY_NAME, PRIMARY_COMMAND, PRIMARY_MODULE
  ALT_COMMANDS, ALT_COMMAND_MODULES
  TERMUX_PYDANTIC_EXTRA_INDEX_URL
  TERMUX_WEB_PACKAGES
USAGE
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --with-web) WITH_WEB=1 ;;
    --dev) WITH_DEV=1 ;;
    --all-extras) WITH_WEB=1; WITH_DEV=1 ;;
    --editable|-e) EDITABLE=1 ;;
    --venv-dir) VENV_DIR="${2:?Missing value for --venv-dir}"; shift ;;
    --shim-dir|--bin-dir) SHIM_DIR="${2:?Missing value for --shim-dir}"; shift ;;
    --python) PYTHON_BIN="${2:?Missing value for --python}"; shift ;;
    --no-modify-shell) MODIFY_SHELL=0 ;;
    --yes|-y) YES=1 ;;
    --force) FORCE=1 ;;
    --uninstall) UNINSTALL=1 ;;
    -h|--help) usage; exit 0 ;;
    --no-upgrade-pip) ui_warn "--no-upgrade-pip is ignored; dependency installation is handled by pip." ;;
    *) ui_err "Unknown option: $1"; usage; exit 2 ;;
  esac
  shift
done

expand_path() {
  local p="$1"
  case "$p" in
    ~) printf '%s\n' "$HOME" ;;
    ~/*) printf '%s/%s\n' "$HOME" "${p#~/}" ;;
    *) printf '%s\n' "$p" ;;
  esac
}

confirm() {
  local message="$1"
  if [[ "$YES" -eq 1 || ! -t 0 ]]; then
    return 0
  fi
  read -r -p "$message [y/N] " reply
  [[ "$reply" =~ ^([Yy]|[Yy][Ee][Ss])$ ]]
}

show_termux_hint() {
  if [[ "$IS_TERMUX" -eq 1 ]]; then
    cat >&2 <<HINT

Termux help:
  pkg update
  pkg install python clang rust make git
  python -m pip install --upgrade pip

If Web install fails, retry with:
  ./install.sh --with-web --force
The previous environment is retained for recovery.
HINT
  fi
}

render_forwarding_shim() {
  printf '#!/usr/bin/env bash\n'
  printf 'exec %q' "$VENV_PY"
  local arg
  for arg in "$@"; do printf ' %q' "$arg"; done
  printf ' "$@"\n'
}

check_shim_ownership() {
  local name="$1"; shift
  local shim_path="${SHIM_DIR}/${name}"
  if [[ -e "$shim_path" || -L "$shim_path" ]]; then
    if [[ -L "$shim_path" || ! -f "$shim_path" ]] || ! render_forwarding_shim "$@" | cmp -s "$shim_path" -; then
      ui_err "Refusing to modify unrelated command: ${shim_path}"
      return 1
    fi
  fi
}

write_forwarding_shim() {
  local shim_name="$1"; shift
  local shim_path="${SHIM_DIR}/${shim_name}"
  check_shim_ownership "$shim_name" "$@" || return $?
  if [[ -f "$shim_path" ]]; then
    if [[ ! -x "$shim_path" ]]; then
      ui_err "Existing command is not executable: ${shim_path}"
      return 1
    fi
    return 0
  fi
  # Publish a fully written executable atomically without replacing a name.
  # Android can deny link(2); Linux/Android API 30+ support renameat2.
  if ! render_forwarding_shim "$@" | "$PYTHON_BIN" -I -B -c '
import errno
import os
import secrets
import stat
import sys

path = sys.argv[1]
parent, name = os.path.split(path)
dirfd = None
fd = None
temp = None
created = None
try:
    raw = sys.stdin.buffer.read(65537)
    if not raw.startswith(b"#!/usr/bin/env bash\nexec ") or not raw.endswith(b"\n") or len(raw) > 65536:
        raise ValueError("invalid rendered command")
    dirfd = os.open(parent or ".", os.O_RDONLY | os.O_DIRECTORY)
    candidate = ".dotcli-shim-" + secrets.token_hex(16)
    fd = os.open(candidate, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=dirfd)
    created = os.fstat(fd)
    temp = candidate
    with os.fdopen(os.dup(fd), "wb") as output:
        output.write(raw)
        output.flush()
        os.fchmod(output.fileno(), 0o700)
        os.fsync(output.fileno())

    try:
        import ctypes
        rename = ctypes.CDLL(None, use_errno=True).renameat2
    except (ImportError, AttributeError, OSError):
        rename = None
    published = False
    if rename is not None:
        rename.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
        rename.restype = ctypes.c_int
        # RENAME_NOREPLACE: reject any existing destination, including symlinks.
        if rename(dirfd, os.fsencode(temp), dirfd, os.fsencode(name), 1) == 0:
            temp = None
            published = True
        else:
            error = ctypes.get_errno()
            if error not in (errno.ENOSYS, errno.EINVAL, errno.EOPNOTSUPP):
                raise OSError(error, os.strerror(error), path)
    if not published:
        # Older platforms may still support atomic hard-link publication.
        # Never substitute a check-then-overwrite rename or a partial copy.
        os.link(temp, name, src_dir_fd=dirfd, dst_dir_fd=dirfd, follow_symlinks=False)
    current = os.stat(name, dir_fd=dirfd, follow_symlinks=False)
    if not stat.S_ISREG(current.st_mode) or (current.st_dev, current.st_ino) != (created.st_dev, created.st_ino):
        raise OSError("command destination changed during publication")
    os.fsync(dirfd)
except (OSError, ValueError) as exc:
    print(f"Could not create command atomically: {path}: {exc}", file=sys.stderr)
    sys.exit(1)
finally:
    if temp is not None:
        try:
            current = os.stat(temp, dir_fd=dirfd, follow_symlinks=False)
            if (current.st_dev, current.st_ino) == (created.st_dev, created.st_ino):
                os.unlink(temp, dir_fd=dirfd)
                os.fsync(dirfd)
            else:
                raise OSError("temporary command identity changed")
        except FileNotFoundError:
            pass
        except OSError as cleanup:
            print(f"Temporary command cleanup required: {path}: {cleanup}", file=sys.stderr)
            sys.exit(1)
    if fd is not None:
        os.close(fd)
    if dirfd is not None:
        os.close(dirfd)
' "$shim_path"; then
    ui_err "Failed to publish command shim: ${shim_path}"
    return 1
  fi
  check_shim_ownership "$shim_name" "$@" || return $?
  if [[ ! -x "$shim_path" ]]; then
    ui_err "Command shim verification failed: ${shim_path}"
    return 1
  fi
}

# Never recursively clear a caller-supplied path. Existing environments are
# moved aside only after identity and safety checks; they remain recoverable.
VENV_BACKUP=""
VENV_PY=""
validate_existing_venv() {
  local physical home_physical repo_physical
  if [[ -L "$VENV_DIR" || ! -d "$VENV_DIR" ]]; then
    ui_err "Refusing unsafe virtual environment: ${VENV_DIR}"
    return 1
  fi
  physical="$(cd -P -- "$VENV_DIR" && pwd -P)" || return 1
  home_physical="$(cd -P -- "$HOME" && pwd -P)" || return 1
  repo_physical="$(cd -P -- "$REPO_DIR" && pwd -P)" || return 1
  if [[ "$physical" == / || "$home_physical/" == "$physical/"* || "$repo_physical/" == "$physical/"* ]]; then
    ui_err "Refusing protected virtual environment path: ${VENV_DIR}"
    return 1
  fi
  if [[ -L "$VENV_DIR/pyvenv.cfg" || ! -f "$VENV_DIR/pyvenv.cfg" ]]; then
    ui_err "Refusing non-virtualenv directory: ${VENV_DIR}"
    return 1
  fi
  if [[ "$VENV_DIR" != "$DEFAULT_VENV_DIR" ]] && {
      [[ -L "$VENV_DIR/.dotcli-install-owner" || ! -f "$VENV_DIR/.dotcli-install-owner" ]] ||
      [[ "$(cat "$VENV_DIR/.dotcli-install-owner")" != "$APP_NAME:$MODULE_NAME" ]];
  }; then
    ui_err "Refusing destructive replacement of unowned custom virtualenv: ${VENV_DIR}"
    return 1
  fi
}

preserve_existing_venv() {
  validate_existing_venv || return $?
  local backup_root
  backup_root="$(mktemp -d "${VENV_DIR}.previous.XXXXXX")" || return $?
  if ! mv -- "$VENV_DIR" "$backup_root/environment"; then
    rmdir -- "$backup_root" || true
    return 1
  fi
  VENV_BACKUP="$backup_root/environment"
  ui_note "Previous virtual environment preserved: ${VENV_BACKUP}"
}

recover_install() {
  local rc=$?
  trap - EXIT
  if [[ "$rc" -ne 0 && -n "$VENV_BACKUP" ]]; then
    if [[ -e "$VENV_DIR" || -L "$VENV_DIR" ]]; then
      if ! mv -- "$VENV_DIR" "${VENV_BACKUP%/*}/failed-candidate"; then
        ui_err "Could not quarantine candidate; original retained at ${VENV_BACKUP}"
        exit "$rc"
      fi
    fi
    if ! mv -- "$VENV_BACKUP" "$VENV_DIR"; then
      ui_err "Could not restore original environment; retained at ${VENV_BACKUP}"
    else
      ui_warn "Restored previous virtual environment."
    fi
  fi
  exit "$rc"
}

ensure_path_in_shell_rc() {
  local rc_file="$1"
  local marker="# ${APP_NAME} shim path"
  local line="export PATH=\"${SHIM_DIR}:\$PATH\" ${marker}"

  [[ "$MODIFY_SHELL" -eq 1 ]] || return 0

  if [[ "$IS_TERMUX" -eq 1 && "$SHIM_DIR" == "${PREFIX:-}/bin" ]]; then
    ui_note "Skipping shell rc PATH edit because Termux already exposes ${SHIM_DIR}"
    return 0
  fi

  mkdir -p "$(dirname "$rc_file")" || return $?
  touch "$rc_file" || return $?

  if grep -Fq "$marker" "$rc_file"; then
    ui_note "PATH snippet already exists in ${rc_file}"
    return 0
  fi

  if [[ ":$PATH:" == *":${SHIM_DIR}:"* ]]; then
    ui_note "${SHIM_DIR} is already on PATH"
    return 0
  fi

  printf '\n%s\n' "$line" >> "$rc_file" || return $?
  ui_ok "Added ${SHIM_DIR} to PATH in ${rc_file}"
}

uninstall() {
  ui_title "Removing ${DISPLAY_NAME}"
  VENV_PY="${VENV_DIR}/bin/python"
  check_shim_ownership "$PRIMARY_COMMAND" -m "$PRIMARY_MODULE" || return $?
  local idx shim_name shim_module
  for idx in "${!ALT_COMMANDS_ARRAY[@]}"; do
    shim_name="${ALT_COMMANDS_ARRAY[$idx]}"
    shim_module="${ALT_COMMAND_MODULES_ARRAY[$idx]:-${PRIMARY_MODULE}}"
    [[ -n "$shim_name" && "$shim_name" != "$PRIMARY_COMMAND" ]] || continue
    check_shim_ownership "$shim_name" -m "$shim_module" || return $?
  done
  if [[ "$VENV_DIR" == "$DEFAULT_VENV_DIR" && ( -e "$VENV_DIR" || -L "$VENV_DIR" ) ]]; then
    preserve_existing_venv || return $?
  fi
  rm -f -- "${SHIM_DIR}/${PRIMARY_COMMAND}" || return $?
  for shim_name in "${ALT_COMMANDS_ARRAY[@]}"; do
    [[ -n "$shim_name" ]] || continue
    rm -f -- "${SHIM_DIR}/${shim_name}" || return $?
  done
  ui_ok "Uninstall complete; any preserved environment can be recovered."
}

VENV_DIR="$(expand_path "$VENV_DIR")" || exit $?
SHIM_DIR="$(expand_path "$SHIM_DIR")" || exit $?

if [[ "$UNINSTALL" -eq 1 ]]; then
  uninstall
  exit $?
fi

ui_title "${DISPLAY_NAME} installer"
ui_note "Repository: ${REPO_DIR}"
ui_note "Virtual environment: ${VENV_DIR}"
ui_note "Shim directory: ${SHIM_DIR}"
ui_note "Python: ${PYTHON_BIN}"
[[ "$IS_TERMUX" -eq 1 ]] && ui_note "Environment: Termux / Android"

if ! confirm "Continue with installation?"; then
  ui_warn "Installation cancelled."
  exit 1
fi

ui_title "Validating environment"

ui_step "Checking Python"
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  ui_err "Python interpreter not found: ${PYTHON_BIN}"
  show_termux_hint
  exit 1
fi
ui_ok "Python detected"

ui_step "Checking repository layout"
if [[ ! -f "${REPO_DIR}/${PYPROJECT_PATH}" ]]; then
  ui_err "${PYPROJECT_PATH} not found. Run this script from the project root."
  exit 1
fi
ui_ok "Project metadata found"

ui_title "Preparing virtual environment"
VENV_PY="${VENV_DIR}/bin/python"
if [[ -L "$VENV_DIR" || ( -e "$VENV_DIR" && ! -d "$VENV_DIR" ) ]]; then
  ui_err "Refusing unsafe virtual environment path: ${VENV_DIR}"
  exit 1
fi
# Check ownership before changing either the environment or command shims.
check_shim_ownership "$PRIMARY_COMMAND" -m "$PRIMARY_MODULE" || exit $?
for idx in "${!ALT_COMMANDS_ARRAY[@]}"; do
  shim_name="${ALT_COMMANDS_ARRAY[$idx]}"
  shim_module="${ALT_COMMAND_MODULES_ARRAY[$idx]:-${PRIMARY_MODULE}}"
  [[ -n "$shim_name" && "$shim_name" != "$PRIMARY_COMMAND" ]] || continue
  check_shim_ownership "$shim_name" -m "$shim_module" || exit $?
done
trap recover_install EXIT
if [[ -d "$VENV_DIR" ]]; then
  validate_existing_venv || exit $?
  if [[ "$FORCE" -eq 1 ]] || [[ ! -x "$VENV_PY" ]] || ! "$VENV_PY" -c "import sys; raise SystemExit(0)" >/dev/null 2>&1; then
    ui_warn "Preserving existing virtual environment before replacement: ${VENV_DIR}"
    preserve_existing_venv || exit $?
  fi
fi
if [[ ! -d "$VENV_DIR" ]]; then
  ui_step "Creating virtual environment"
  "$PYTHON_BIN" -m venv "$VENV_DIR" || exit $?
  ui_ok "Virtual environment created"
else
  ui_ok "Using existing virtual environment"
fi
if [[ ! -x "$VENV_PY" ]] || ! "$VENV_PY" -c "import sys; raise SystemExit(0)" >/dev/null 2>&1; then
  ui_err "Invalid virtual environment: ${VENV_DIR}"
  exit 1
fi

pip_install_target="."
INSTALL_WEB_WITH_PIP=0

if [[ "$WITH_WEB" -eq 1 && "$WITH_DEV" -eq 1 ]]; then
  pip_install_target=".[web,dev]"
elif [[ "$WITH_WEB" -eq 1 ]]; then
  pip_install_target=".[web]"
elif [[ "$WITH_DEV" -eq 1 ]]; then
  pip_install_target=".[dev]"
fi

if [[ "$IS_TERMUX" -eq 1 && "$WITH_WEB" -eq 1 ]]; then
  INSTALL_WEB_WITH_PIP=1
  if [[ "$WITH_DEV" -eq 1 ]]; then
    pip_install_target=".[dev]"
  else
    pip_install_target="."
  fi
  ui_note "Termux detected: requested web dependencies will use the Android pydantic-core index."
fi

ui_title "Installing dependencies"
ui_step "Upgrading pip"
"$VENV_PY" -m pip install --upgrade pip || exit $?
ui_ok "pip upgraded"

ui_step "Installing project with pip"
(
  cd "$REPO_DIR" || exit $?
  "$VENV_PY" -m pip install -e "$pip_install_target"
) || exit $?
ui_ok "Base installation complete"

if [[ "$INSTALL_WEB_WITH_PIP" -eq 1 ]]; then
  ui_step "Installing Termux web dependencies with pip"
  "$VENV_PY" -m pip install \
    --extra-index-url "$TERMUX_PYDANTIC_EXTRA_INDEX_URL" \
    "${TERMUX_WEB_PACKAGES_ARRAY[@]}" || exit $?
  ui_ok "Termux web dependencies installed"
fi

ui_title "Verification"
ui_step "Checking module entry point"
"$VENV_PY" -m "$MODULE_NAME" --help >/dev/null || exit $?
ui_ok "Python entry point works"

if [[ ! -f "${REPO_DIR}/${MANPAGE_SOURCE}" ]]; then
  ui_err "Manpage source was not found at: ${MANPAGE_SOURCE}"
  exit 1
fi

manpage_target="${VENV_DIR}/share/man/man1/${PRIMARY_COMMAND}.1"
mkdir -p "$(dirname "$manpage_target")" || exit $?
cp "${REPO_DIR}/${MANPAGE_SOURCE}" "$manpage_target" || exit $?
ui_ok "Installed man page: ${manpage_target}"

printf '%s:%s\n' "$APP_NAME" "$MODULE_NAME" > "$VENV_DIR/.dotcli-install-owner" || exit $?

ui_title "Creating commands"
mkdir -p "$SHIM_DIR" || exit $?

ui_step "Writing primary command shim"
write_forwarding_shim "$PRIMARY_COMMAND" -m "$PRIMARY_MODULE" || exit $?
ui_ok "Created ${SHIM_DIR}/${PRIMARY_COMMAND}"

for idx in "${!ALT_COMMANDS_ARRAY[@]}"; do
  shim_name="${ALT_COMMANDS_ARRAY[$idx]}"
  shim_module="${ALT_COMMAND_MODULES_ARRAY[$idx]:-${PRIMARY_MODULE}}"
  [[ -n "$shim_name" ]] || continue
  [[ "$shim_name" == "$PRIMARY_COMMAND" ]] && continue
  ui_step "Writing alias shim: ${shim_name}"
  write_forwarding_shim "$shim_name" -m "$shim_module" || exit $?
  ui_ok "Created ${SHIM_DIR}/${shim_name}"
done

ui_title "Shell integration"
case "${SHELL:-}" in
  */zsh) ensure_path_in_shell_rc "${HOME}/.zshrc" || exit $? ;;
  */bash) ensure_path_in_shell_rc "${HOME}/.bashrc" || exit $? ;;
  *)
    if [[ "$IS_TERMUX" -eq 1 ]]; then
      ensure_path_in_shell_rc "${HOME}/.bashrc" || exit $?
    elif [[ -f "${HOME}/.zshrc" ]]; then
      ensure_path_in_shell_rc "${HOME}/.zshrc" || exit $?
    else
      ensure_path_in_shell_rc "${HOME}/.profile" || exit $?
    fi
    ;;
esac

cat <<DONE

${C_GREEN}${C_BOLD}${DISPLAY_NAME} installed successfully.${C_RESET}

  Command:      ${PRIMARY_COMMAND}
  Shim dir:     ${SHIM_DIR}
  Virtualenv:   ${VENV_DIR}
  Module:       ${MODULE_NAME}

Next steps:
  ${PRIMARY_COMMAND} --help
  ${PRIMARY_COMMAND} web --reload

DONE
