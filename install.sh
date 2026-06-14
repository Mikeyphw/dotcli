#!/usr/bin/env bash

set -Eeuo pipefail

APP_NAME="dotcli"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEFAULT_VENV_DIR="${REPO_DIR}/.venv"
DEFAULT_SHIM_DIR="${HOME}/.local/bin"
ANDROID_PYDANTIC_SOURCE_URL="https://eutalix.github.io/android-pydantic-core/"

IS_TERMUX=0
if [[ -n "${TERMUX_VERSION:-}" || "${PREFIX:-}" == *"/com.termux/"* || "${PREFIX:-}" == "/data/data/com.termux/files/usr" ]]; then
  IS_TERMUX=1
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

expand_path() {
  local p="$1"
  case "$p" in
    ~) printf '%s\n' "$HOME" ;;
    ~/*) printf '%s/%s\n' "$HOME" "${p#~/}" ;;
    *) printf '%s\n' "$p" ;;
  esac
}

log() { printf '\033[1;34m[%s install]\033[0m %s\n' "$APP_NAME" "$*"; }
warn() { printf '\033[1;33m[%s install]\033[0m %s\n' "$APP_NAME" "$*" >&2; }
err() { printf '\033[1;31m[%s install]\033[0m %s\n' "$APP_NAME" "$*" >&2; }

show_termux_hint() {
  if [[ "$IS_TERMUX" -eq 1 ]]; then
    cat >&2 <<HINT

Termux hint:
  pkg update
  pkg install python clang rust make git
  python -m pip install --upgrade pip poetry

Clean retry:
  rm -rf "${REPO_DIR}/.venv"
  ./install.sh

HINT
  fi
}

VENV_DIR="$DEFAULT_VENV_DIR"
SHIM_DIR="$DEFAULT_SHIM_DIR"
PYTHON_BIN="$(select_default_python)"
POETRY_BIN="${POETRY:-poetry}"
INSTALL_WEB_WITH_PIP=0
VENV_PYTHON="${VENV_DIR}/bin/python"

usage() {
  cat <<USAGE
DotCLI installer

Usage:
  ./install.sh

Environment:
  PYTHON    Override the Python interpreter
  POETRY    Override the Poetry executable

USAGE
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  usage
  exit 0
fi

VENV_DIR="$(expand_path "$VENV_DIR")"
SHIM_DIR="$(expand_path "$SHIM_DIR")"

venv_is_valid() {
  [[ -x "$VENV_PYTHON" ]] || return 1
  "$VENV_PYTHON" -c 'import sys; raise SystemExit(0 if sys.prefix != sys.base_prefix else 1)' >/dev/null 2>&1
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
    y|Y|yes|YES)
      ;;
    *)
      err "Poetry is required."
      exit 1
      ;;
  esac

  if ! "$PYTHON_BIN" -m pip install --user poetry; then
    err "Failed to install Poetry."
    exit 1
  fi

  if command -v poetry >/dev/null 2>&1; then
    POETRY_BIN="$(command -v poetry)"
    return 0
  fi

  if [[ -x "${HOME}/.local/bin/poetry" ]]; then
    POETRY_BIN="${HOME}/.local/bin/poetry"
    return 0
  fi

  err "Poetry was installed, but the executable is still not available on PATH."
  err "Try adding ${HOME}/.local/bin to PATH and rerun the installer."
  exit 1
}

poetry_env() {
  PATH="${VENV_DIR}/bin:${PATH}" \
  VIRTUAL_ENV="$VENV_DIR" \
  POETRY_VIRTUALENVS_CREATE=false \
  POETRY_VIRTUALENVS_IN_PROJECT=false \
  "$@"
}

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  err "Python interpreter not found: ${PYTHON_BIN}"
  show_termux_hint
  exit 1
fi

if [[ ! -f "${REPO_DIR}/pyproject.toml" ]]; then
  err "pyproject.toml not found. Run this script from the dotcli repository."
  exit 1
fi

if ! grep -q '^\[tool\.poetry\]' "${REPO_DIR}/pyproject.toml"; then
  err "Poetry metadata was not found in pyproject.toml."
  exit 1
fi

log "Repository: ${REPO_DIR}"
log "Virtual environment: ${VENV_DIR}"
log "Shim directory: ${SHIM_DIR}"
log "Python: ${PYTHON_BIN}"

if [[ "$IS_TERMUX" -eq 1 ]]; then
  log "Termux detected"
  INSTALL_WEB_WITH_PIP=1
fi

if [[ -d "$VENV_DIR" ]]; then
  if venv_is_valid; then
    log "Using existing virtual environment"
  else
    warn "Repairing virtual environment at: ${VENV_DIR}"
    "$PYTHON_BIN" -m venv --clear "$VENV_DIR"
  fi
else
  log "Creating virtual environment"
  "$PYTHON_BIN" -m venv "$VENV_DIR"
fi

VENV_PY="${VENV_DIR}/bin/python"

if [[ ! -x "$VENV_PY" ]]; then
  err "Invalid virtual environment: ${VENV_DIR}"
  exit 1
fi

if ! "$VENV_PY" -m pip --version >/dev/null 2>&1; then
  err "pip is not available for ${VENV_PY}"
  exit 1
fi

ensure_poetry
log "Poetry: ${POETRY_BIN}"

poetry_args=("install")
if [[ "$INSTALL_WEB_WITH_PIP" -eq 0 ]]; then
  poetry_args+=("--extras" "web")
fi

if [[ "$INSTALL_WEB_WITH_PIP" -eq 1 ]]; then
  log "Termux detected: Web dependencies will be installed with pip, not Poetry"
fi

cd "$REPO_DIR"

log "Installing package with Poetry: ${POETRY_BIN} ${poetry_args[*]}"
if ! poetry_env "$POETRY_BIN" "${poetry_args[@]}"; then
  err "Poetry install failed."
  show_termux_hint
  exit 1
fi

if [[ "$INSTALL_WEB_WITH_PIP" -eq 1 ]]; then
  log "Installing Termux web dependencies with pip"

  "$VENV_PY" -m pip install --upgrade pip
  "$VENV_PY" -m pip install \
    --extra-index-url "$ANDROID_PYDANTIC_SOURCE_URL" \
    "pydantic==2.12.5" \
    "pydantic-core==2.41.5" \
    "fastapi>=0.115.0,<1.0" \
    "jinja2>=3.1.0,<4.0" \
    "uvicorn>=0.30.0,<1.0" \
    "python-multipart>=0.0.9,<1.0"
fi

log "Verifying the installed module entry point"
"$VENV_PY" -m dotcli --help >/dev/null

mkdir -p "$SHIM_DIR"

log "Writing primary shim: ${SHIM_DIR}/dotcli"
cat > "${SHIM_DIR}/dotcli" <<SHIM
#!/usr/bin/env bash
exec "${VENV_PY}" -m dotcli "\$@"
SHIM
chmod +x "${SHIM_DIR}/dotcli"

log "Writing web shim: ${SHIM_DIR}/dotcli-web"
cat > "${SHIM_DIR}/dotcli-web" <<SHIM
#!/usr/bin/env bash
exec "${VENV_PY}" -m dotcli.web.server "\$@"
SHIM
chmod +x "${SHIM_DIR}/dotcli-web"

manpage_source="${REPO_DIR}/man/dotcli.1"
manpage_target="${VENV_DIR}/share/man/man1/dotcli.1"

if [[ ! -f "$manpage_source" ]]; then
  err "dotcli manpage source was not found at: ${manpage_source}"
  exit 1
fi

mkdir -p "$(dirname "$manpage_target")"
cp "$manpage_source" "$manpage_target"

log "Checking installation"
"$SHIM_DIR/dotcli" --help >/dev/null

cat <<DONE

DotCLI installed successfully.

Command shims:
  ${SHIM_DIR}/dotcli
  ${SHIM_DIR}/dotcli-web

dotcli path: ${SHIM_DIR}/dotcli
dotcli-web path: ${SHIM_DIR}/dotcli-web

dotcli on PATH: ${SHIM_DIR}/dotcli
dotcli-web on PATH: ${SHIM_DIR}/dotcli-web

Virtual environment:
  ${VENV_DIR}

Try:
  dotcli --help
  dotcli web --reload

DONE
