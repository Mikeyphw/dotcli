import os
import shutil
import stat
import subprocess
from contextlib import contextmanager
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "install.sh"


def _write_executable(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def _fake_venv_python_script(log_path: Path, validate_exit_code: int = 0) -> str:
    return "\n".join(
        [
            "#!/bin/bash",
            f'printf \'%s\\n\' "$0 $@" >> "{log_path}"',
            'if [[ "$1" == "-c" ]]; then',
            f"  exit {validate_exit_code}",
            "fi",
            'if [[ "$1" == "-m" && "$2" == "pip" && "$3" == "--version" ]]; then',
            '  printf \'%s\\n\' "pip 25.0 from fake-venv"',
            "  exit 0",
            "fi",
            'if [[ "$1" == "-m" && "$2" == "pip" && "$3" == "install" ]]; then',
            "  exit 0",
            "fi",
            'if [[ "$1" == "-m" && "$2" == "dotcli" && "$3" == "--help" ]]; then',
            "  exit 0",
            "fi",
            'if [[ "$1" == "-m" && "$2" == "dotcli.web.server" ]]; then',
            "  exit 0",
            "fi",
            'printf \'%s\\n\' "unexpected venv python args: $*" >&2',
            "exit 1",
            "",
        ]
    )


def _write_fake_venv_python(path: Path, log_path: Path, validate_exit_code: int = 0) -> None:
    _write_executable(path, _fake_venv_python_script(log_path, validate_exit_code=validate_exit_code))


def _fake_python3_script(log_path: Path, home_dir: Path) -> str:
    venv_python_script = _fake_venv_python_script(log_path).splitlines()
    poetry_script = [
        "#!/bin/bash",
        f'printf \'%s\\n\' "$0 $@" >> "{log_path}"',
        'if [[ "$1" == "install" ]]; then',
        "  exit 0",
        "fi",
        'printf \'%s\\n\' "unexpected poetry args: $*" >&2',
        "exit 1",
        "",
    ]
    lines = [
        "#!/bin/bash",
        f'printf \'%s\\n\' "$0 $@" >> "{log_path}"',
        'if [[ "$1" == "-m" && "$2" == "venv" ]]; then',
        '  if [[ "$3" == "--clear" ]]; then',
        '    _venv_dir="$4"',
        "  else",
        '    _venv_dir="$3"',
        "  fi",
        '  mkdir -p "$_venv_dir/bin"',
        '  cat > "$_venv_dir/bin/python" <<\'EOF\'',
        *venv_python_script,
        "EOF",
        '  chmod +x "$_venv_dir/bin/python"',
        "  exit 0",
        "fi",
        'if [[ "$1" == "-m" && "$2" == "pip" && "$3" == "install" && "$4" == "--user" && "$5" == "poetry" ]]; then',
        f'  mkdir -p "{home_dir}/.local/bin"',
        f'  cat > "{home_dir}/.local/bin/poetry" <<\'EOF\'',
        *poetry_script,
        "EOF",
        f'  chmod +x "{home_dir}/.local/bin/poetry"',
        "  exit 0",
        "fi",
        'printf \'%s\\n\' "unexpected python args: $*" >&2',
        "exit 1",
        "",
    ]
    return "\n".join(lines)


def _write_fake_python3(path: Path, log_path: Path, home_dir: Path) -> None:
    _write_executable(path, _fake_python3_script(log_path, home_dir))


def _write_fake_poetry(path: Path, log_path: Path) -> None:
    _write_executable(
        path,
        "\n".join(
            [
                "#!/bin/bash",
                f'printf \'%s\\n\' "$0 $@" >> "{log_path}"',
                'if [[ "$1" == "install" ]]; then',
                "  exit 0",
                "fi",
                'printf \'%s\\n\' "unexpected poetry args: $*" >&2',
                "exit 1",
                "",
            ]
        ),
    )


def _test_path(tools_dir: Path) -> str:
    return f"{tools_dir}:/bin"


@contextmanager
def _isolated_repo_venv():
    repo_venv = REPO_ROOT / ".venv"
    backup_venv = None

    if repo_venv.exists() or repo_venv.is_symlink():
        backup_venv = repo_venv.parent / ".venv.test-backup"
        if backup_venv.exists():
            shutil.rmtree(backup_venv)
        repo_venv.rename(backup_venv)

    try:
        if repo_venv.exists():
            if repo_venv.is_dir():
                shutil.rmtree(repo_venv)
            else:
                repo_venv.unlink()
        yield repo_venv
    finally:
        if repo_venv.exists():
            if repo_venv.is_dir():
                shutil.rmtree(repo_venv)
            else:
                repo_venv.unlink()
        if backup_venv is not None and backup_venv.exists():
            backup_venv.rename(repo_venv)


def test_install_script_success_with_fake_tools(tmp_path):
    tools_dir = tmp_path / "tools"
    home_dir = tmp_path / "home"
    log_path = tmp_path / "install.log"
    repo_venv = REPO_ROOT / ".venv"
    tools_dir.mkdir()
    home_dir.mkdir()

    fake_python = tools_dir / "python3"
    fake_poetry = tools_dir / "poetry"
    _write_fake_python3(fake_python, log_path, home_dir)
    _write_fake_poetry(fake_poetry, log_path)

    env = {
        "PATH": _test_path(tools_dir),
        "HOME": str(home_dir),
        "PYTHON": str(fake_python),
        "POETRY": "poetry",
    }

    with _isolated_repo_venv():
        result = subprocess.run(
            ["/bin/bash", str(SCRIPT)],
            cwd=REPO_ROOT,
            env=env,
            text=True,
            capture_output=True,
            check=True,
        )

    log_lines = log_path.read_text(encoding="utf-8").splitlines()
    log_text = " ".join(line.strip() for line in log_lines)
    installed_manpage = repo_venv / "share" / "man" / "man1" / "dotcli.1"
    venv_python = repo_venv / "bin" / "python"
    local_bin_dir = home_dir / ".local" / "bin"
    dotcli_shim = local_bin_dir / "dotcli"
    dotcli_web_shim = local_bin_dir / "dotcli-web"

    assert f"{fake_python} -m venv {repo_venv}" in log_text
    assert f"{fake_poetry} install --extras web" in log_text
    assert f"{venv_python} -m dotcli --help" in log_text
    assert f"Poetry: {fake_poetry}" in result.stdout
    assert f"dotcli path: {dotcli_shim}" in result.stdout
    assert f"dotcli-web path: {dotcli_web_shim}" in result.stdout
    assert f"dotcli on PATH: {dotcli_shim}" in result.stdout
    assert installed_manpage.exists()
    assert ".TH DOTCLI 1" in installed_manpage.read_text(encoding="utf-8")
    assert dotcli_shim.is_file()
    assert os.access(dotcli_shim, os.X_OK)
    assert f'exec "{venv_python}" -m dotcli "$@"' in dotcli_shim.read_text(encoding="utf-8")
    assert dotcli_web_shim.is_file()
    assert os.access(dotcli_web_shim, os.X_OK)
    assert f'exec "{venv_python}" -m dotcli.web.server "$@"' in dotcli_web_shim.read_text(encoding="utf-8")


def test_install_script_repairs_invalid_existing_venv(tmp_path):
    tools_dir = tmp_path / "tools"
    home_dir = tmp_path / "home"
    log_path = tmp_path / "install.log"
    repo_venv = REPO_ROOT / ".venv"
    tools_dir.mkdir()
    home_dir.mkdir()

    fake_python = tools_dir / "python3"
    fake_poetry = tools_dir / "poetry"
    _write_fake_python3(fake_python, log_path, home_dir)
    _write_fake_poetry(fake_poetry, log_path)

    env = {
        "PATH": _test_path(tools_dir),
        "HOME": str(home_dir),
        "PYTHON": str(fake_python),
        "POETRY": "poetry",
    }

    with _isolated_repo_venv():
        repo_venv.mkdir()
        (repo_venv / "bin").mkdir()
        _write_fake_venv_python(repo_venv / "bin" / "python", log_path, validate_exit_code=1)

        result = subprocess.run(
            ["/bin/bash", str(SCRIPT)],
            cwd=REPO_ROOT,
            env=env,
            text=True,
            capture_output=True,
            check=True,
        )

    log_lines = log_path.read_text(encoding="utf-8").splitlines()
    log_text = " ".join(line.strip() for line in log_lines)
    assert f"{fake_python} -m venv --clear {repo_venv}" in log_text
    assert "Repairing virtual environment at:" in result.stderr


def test_install_script_offers_to_install_poetry_and_exits_when_declined(tmp_path):
    tools_dir = tmp_path / "tools"
    home_dir = tmp_path / "home"
    log_path = tmp_path / "install.log"
    tools_dir.mkdir()
    home_dir.mkdir()

    fake_python = tools_dir / "python3"
    _write_fake_python3(fake_python, log_path, home_dir)

    env = {
        "PATH": _test_path(tools_dir),
        "HOME": str(home_dir),
        "PYTHON": str(fake_python),
        "POETRY": "/nonexistent/poetry",
    }

    with _isolated_repo_venv():
        result = subprocess.run(
            ["/bin/bash", str(SCRIPT)],
            cwd=REPO_ROOT,
            env=env,
            text=True,
            input="n\n",
            capture_output=True,
            check=False,
        )

    assert result.returncode == 1
    assert "Install Poetry now?" in result.stdout
    assert "Poetry is required." in result.stderr
    assert "pip install --user poetry" not in log_path.read_text(encoding="utf-8")


def test_install_script_bootstraps_poetry_when_accepted(tmp_path):
    tools_dir = tmp_path / "tools"
    home_dir = tmp_path / "home"
    log_path = tmp_path / "install.log"
    tools_dir.mkdir()
    home_dir.mkdir()

    fake_python = tools_dir / "python3"
    _write_fake_python3(fake_python, log_path, home_dir)

    env = {
        "PATH": _test_path(tools_dir),
        "HOME": str(home_dir),
        "PYTHON": str(fake_python),
        "POETRY": "/nonexistent/poetry",
    }

    with _isolated_repo_venv():
        result = subprocess.run(
            ["/bin/bash", str(SCRIPT)],
            cwd=REPO_ROOT,
            env=env,
            text=True,
            input="y\n",
            capture_output=True,
            check=True,
        )

    log_lines = log_path.read_text(encoding="utf-8").splitlines()
    log_text = " ".join(line.strip() for line in log_lines)
    poetry_path = home_dir / ".local" / "bin" / "poetry"

    assert f"{fake_python} -m pip install --user poetry" in log_text
    assert f"{poetry_path} install --extras web" in log_text
    assert f"Poetry: {poetry_path}" in result.stdout
    assert poetry_path.exists()


def test_install_script_uses_termux_pydantic_workaround(tmp_path):
    tools_dir = tmp_path / "tools"
    home_dir = tmp_path / "home"
    log_path = tmp_path / "install.log"
    tools_dir.mkdir()
    home_dir.mkdir()

    fake_python = tools_dir / "python3"
    fake_poetry = tools_dir / "poetry"
    _write_fake_python3(fake_python, log_path, home_dir)
    _write_fake_poetry(fake_poetry, log_path)

    env = {
        "PATH": _test_path(tools_dir),
        "HOME": str(home_dir),
        "TERMUX_VERSION": "1",
        "PYTHON": str(fake_python),
        "POETRY": "poetry",
    }

    with _isolated_repo_venv():
        result = subprocess.run(
            ["/bin/bash", str(SCRIPT)],
            cwd=REPO_ROOT,
            env=env,
            text=True,
            capture_output=True,
            check=True,
        )

    log_lines = log_path.read_text(encoding="utf-8").splitlines()
    log_text = " ".join(line.strip() for line in log_lines)
    assert f"{fake_poetry} install" in log_text and "--extras web" not in log_text
    assert "--extra-index-url https://eutalix.github.io/android-pydantic-core/" in log_text
    assert "pydantic==2.12.5" in log_text
    assert "pydantic-core==2.41.5" in log_text
    assert "Termux detected" in result.stdout
    assert "Termux detected: Web dependencies will be installed with pip, not Poetry" in result.stdout
