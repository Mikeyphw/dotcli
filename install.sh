#!/usr/bin/env bash
set -Eeuo pipefail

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
POETRY_BIN="${POETRY:-poetry}"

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
  --editable, -e         Compatibility flag (Poetry already installs editable)
  --venv-dir PATH        Virtual environment path
  --shim-dir PATH        Directory for command shims
  --python PATH          Python interpreter to use
  --poetry PATH          Poetry executable to use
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
    --poetry) POETRY_BIN="${2:?Missing value for --poetry}"; shift ;;
    --no-modify-shell) MODIFY_SHELL=0 ;;
    --yes|-y) YES=1 ;;
    --force) FORCE=1 ;;
    --uninstall) UNINSTALL=1 ;;
    -h|--help) usage; exit 0 ;;
    --no-upgrade-pip) ui_warn "--no-upgrade-pip is ignored; dependency installation is handled by Poetry/pip as needed." ;;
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
  python -m pip install --upgrade pip poetry

If Web install fails, retry with:
  rm -f poetry.lock
  rm -rf ~/.cache/pypoetry/virtualenvs/${APP_NAME}-*
  rm -rf "${DEFAULT_VENV_DIR}"
  ./install.sh --with-web --force
HINT
  fi
}

ensure_poetry() {
  if command -v "$POETRY_BIN" >/dev/null 2>&1; then
    POETRY_BIN="$(command -v "$POETRY_BIN")"
    return 0
  fi

  if [[ -x "${HOME}/.local/bin/poetry" ]]; then
    POETRY_BIN="${HOME}/.local/bin/poetry"
    return 0
  fi

  printf '%s\n' "Poetry was not found."
  printf '%s\n' "Install it with:"
  printf '%s\n' "  ${PYTHON_BIN} -m pip install --user poetry"
  printf '%s' "Install Poetry now? [y/N] "
  if ! read -r reply; then
    reply=""
  fi
  case "${reply:-}" in
    y|Y|yes|YES) ;;
    *)
      ui_err "Poetry is required."
      exit 1
      ;;
  esac

  if ! "$PYTHON_BIN" -m pip install --user poetry; then
    ui_err "Failed to install Poetry."
    exit 1
  fi

  if [[ -x "${HOME}/.local/bin/poetry" ]]; then
    POETRY_BIN="${HOME}/.local/bin/poetry"
    return 0
  fi

  if command -v poetry >/dev/null 2>&1; then
    POETRY_BIN="$(command -v poetry)"
    return 0
  fi

  ui_err "Poetry was installed, but the executable is still not available on PATH."
  exit 1
}

poetry_env() {
  PATH="${VENV_DIR}/bin:${PATH}" \
  VIRTUAL_ENV="$VENV_DIR" \
  POETRY_VIRTUALENVS_CREATE=false \
  POETRY_VIRTUALENVS_IN_PROJECT=false \
  "$@"
}

write_forwarding_shim() {
  local shim_name="$1"
  shift
  local shim_path="${SHIM_DIR}/${shim_name}"
  {
    printf '#!/usr/bin/env bash\n'
    printf 'exec %q' "$VENV_PY"
    local arg
    for arg in "$@"; do
      printf ' %q' "$arg"
    done
    printf ' "$@"\n'
  } > "$shim_path"
  chmod +x "$shim_path"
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

  mkdir -p "$(dirname "$rc_file")"
  touch "$rc_file"

  if grep -Fq "$marker" "$rc_file"; then
    ui_note "PATH snippet already exists in ${rc_file}"
    return 0
  fi

  if [[ ":$PATH:" == *":${SHIM_DIR}:"* ]]; then
    ui_note "${SHIM_DIR} is already on PATH"
    return 0
  fi

  printf '\n%s\n' "$line" >> "$rc_file"
  ui_ok "Added ${SHIM_DIR} to PATH in ${rc_file}"
}

uninstall() {
  ui_title "Removing ${DISPLAY_NAME}"
  rm -f "${SHIM_DIR}/${PRIMARY_COMMAND}"

  local idx shim_name shim_module
  for idx in "${!ALT_COMMANDS_ARRAY[@]}"; do
    shim_name="${ALT_COMMANDS_ARRAY[$idx]}"
    shim_module="${ALT_COMMAND_MODULES_ARRAY[$idx]:-${PRIMARY_MODULE}}"
    [[ -n "$shim_name" ]] || continue
    rm -f "${SHIM_DIR}/${shim_name}"
  done

  if [[ "$VENV_DIR" == "$DEFAULT_VENV_DIR" ]]; then
    rm -rf "$VENV_DIR"
    ui_ok "Removed virtual environment: ${VENV_DIR}"
  else
    ui_warn "Custom virtual environment not removed automatically: ${VENV_DIR}"
  fi

  ui_ok "Uninstall complete"
}

VENV_DIR="$(expand_path "$VENV_DIR")"
SHIM_DIR="$(expand_path "$SHIM_DIR")"

if [[ "$UNINSTALL" -eq 1 ]]; then
  uninstall
  exit 0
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

ui_step "Checking Poetry"
ensure_poetry
ui_ok "Poetry detected"

ui_title "Preparing virtual environment"

if [[ -d "$VENV_DIR" && "$FORCE" -eq 1 ]]; then
  ui_warn "Removing existing virtual environment because --force was used"
  rm -rf "$VENV_DIR"
fi

if [[ ! -d "$VENV_DIR" ]]; then
  ui_step "Creating virtual environment"
  "$PYTHON_BIN" -m venv "$VENV_DIR"
  ui_ok "Virtual environment created"
else
  ui_ok "Using existing virtual environment"
fi

VENV_PY="${VENV_DIR}/bin/python"
if [[ ! -x "$VENV_PY" ]]; then
  ui_err "Invalid virtual environment: ${VENV_DIR}"
  exit 1
fi

poetry_args=("install")
INSTALL_WEB_WITH_PIP=0

if [[ "$WITH_DEV" -eq 1 ]]; then
  poetry_args+=("--with" "dev")
fi

if [[ "$WITH_WEB" -eq 1 ]]; then
  if [[ "$IS_TERMUX" -eq 1 ]]; then
    INSTALL_WEB_WITH_PIP=1
    ui_note "Termux detected: web dependencies will be installed with pip with the Android pydantic-core index."
  else
    poetry_args+=("--extras" "web")
  fi
fi

if [[ "$EDITABLE" -eq 1 ]]; then
  ui_note "--editable was passed; Poetry already installs the project in editable mode."
fi

ui_title "Installing dependencies"
ui_step "Running Poetry install"
(
  cd "$REPO_DIR"
  poetry_env "$POETRY_BIN" "${poetry_args[@]}"
)
ui_ok "Base installation complete"

if [[ "$INSTALL_WEB_WITH_PIP" -eq 1 ]]; then
  ui_step "Installing Termux web dependencies with pip"
  "$VENV_PY" -m pip install --upgrade pip
  "$VENV_PY" -m pip install \
    --extra-index-url "$TERMUX_PYDANTIC_EXTRA_INDEX_URL" \
    "${TERMUX_WEB_PACKAGES_ARRAY[@]}"
  ui_ok "Termux web dependencies installed"
fi

ui_title "Creating commands"
mkdir -p "$SHIM_DIR"

ui_step "Writing primary command shim"
write_forwarding_shim "$PRIMARY_COMMAND" -m "$PRIMARY_MODULE"
ui_ok "Created ${SHIM_DIR}/${PRIMARY_COMMAND}"

for idx in "${!ALT_COMMANDS_ARRAY[@]}"; do
  shim_name="${ALT_COMMANDS_ARRAY[$idx]}"
  shim_module="${ALT_COMMAND_MODULES_ARRAY[$idx]:-${PRIMARY_MODULE}}"
  [[ -n "$shim_name" ]] || continue
  [[ "$shim_name" == "$PRIMARY_COMMAND" ]] && continue
  ui_step "Writing alias shim: ${shim_name}"
  write_forwarding_shim "$shim_name" -m "$shim_module"
  ui_ok "Created ${SHIM_DIR}/${shim_name}"
done

ui_title "Shell integration"
case "${SHELL:-}" in
  */zsh) ensure_path_in_shell_rc "${HOME}/.zshrc" ;;
  */bash) ensure_path_in_shell_rc "${HOME}/.bashrc" ;;
  *)
    if [[ "$IS_TERMUX" -eq 1 ]]; then
      ensure_path_in_shell_rc "${HOME}/.bashrc"
    elif [[ -f "${HOME}/.zshrc" ]]; then
      ensure_path_in_shell_rc "${HOME}/.zshrc"
    else
      ensure_path_in_shell_rc "${HOME}/.profile"
    fi
    ;;
esac

ui_title "Verification"
ui_step "Checking module entry point"
"$VENV_PY" -m "$MODULE_NAME" --help >/dev/null
ui_ok "Python entry point works"

if [[ ! -f "${REPO_DIR}/${MANPAGE_SOURCE}" ]]; then
  ui_err "Manpage source was not found at: ${MANPAGE_SOURCE}"
  exit 1
fi

manpage_target="${VENV_DIR}/share/man/man1/${PRIMARY_COMMAND}.1"
mkdir -p "$(dirname "$manpage_target")"
cp "${REPO_DIR}/${MANPAGE_SOURCE}" "$manpage_target"
ui_ok "Installed man page: ${manpage_target}"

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
