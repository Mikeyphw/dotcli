import os
import stat
import subprocess
import shutil
from contextlib import contextmanager
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "install-dotcli.zsh"


def _write_executable(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def _write_fake_venv_python(
    path: Path, log_path: Path, install_exit_code: int = 0, validate_exit_code: int = 0
) -> None:
    _write_executable(
        path,
        f"""#!/usr/bin/env zsh
print -r -- "$0 $@" >> "{log_path}"
if [[ "$1" == "-c" ]]; then
  exit {validate_exit_code}
fi
if [[ "$1" == "-m" && "$2" == "pip" && "$3" == "--version" ]]; then
  print -r -- "pip 25.0 from fake-venv"
  exit 0
fi
if [[ "$1" == "-m" && "$2" == "pip" && "$3" == "install" ]]; then
  exit {install_exit_code}
fi
print -u2 -- "unexpected venv python args: $@"
exit 1
""",
    )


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
    venv_dir = REPO_ROOT / ".venv"
    log_path = tmp_path / "python.log"
    tools_dir.mkdir()
    home_dir.mkdir()

    fake_python = tools_dir / "python3"

    _write_executable(
        fake_python,
        f"""#!/usr/bin/env zsh
print -r -- "$0 $@" >> "{log_path}"
if [[ "$1" == "-m" && "$2" == "venv" ]]; then
  if [[ "$3" == "--clear" ]]; then
    _write_venv_dir="$4"
  else
    _write_venv_dir="$3"
  fi
  mkdir -p "$_write_venv_dir/bin"
  _write_fake_python="$_write_venv_dir/bin/python"
  cat > "$_write_fake_python" <<'EOF'
#!/usr/bin/env zsh
print -r -- "$0 $@" >> "{log_path}"
if [[ "$1" == "-m" && "$2" == "pip" && "$3" == "--version" ]]; then
  print -r -- "pip 25.0 from fake-venv"
  exit 0
fi
if [[ "$1" == "-m" && "$2" == "pip" && "$3" == "install" ]]; then
  exit 0
fi
print -u2 -- "unexpected venv python args: $@"
exit 1
EOF
  chmod +x "$_write_fake_python"
  exit 0
fi
print -u2 -- "unexpected python args: $@"
exit 1
""",
    )

    env = os.environ.copy()
    env["PATH"] = f"{tools_dir}:{env['PATH']}"
    env["HOME"] = str(home_dir)

    with _isolated_repo_venv():
        result = subprocess.run(
            ["/usr/bin/env", "zsh", str(SCRIPT)],
            cwd=REPO_ROOT,
            env=env,
            text=True,
            capture_output=True,
            check=True,
        )

        log_lines = log_path.read_text(encoding="utf-8").splitlines()
        installed_manpage = venv_dir / "share" / "man" / "man1" / "dotcli.1"
        venv_python = venv_dir / "bin" / "python"
        local_bin_dir = home_dir / ".local" / "bin"
        local_dotcli = local_bin_dir / "dotcli"
        local_dotcli_web = local_bin_dir / "dotcli-web"
        assert any(f"{fake_python} -m venv {venv_dir}" in line for line in log_lines)
        assert any(f"{venv_python} -m pip --version" in line for line in log_lines)
        assert any(
            f"{venv_python} -m pip install rich>=10.0.0 ruamel.yaml>=0.18.0 json5>=0.9.0" in line
            for line in log_lines
        )
        assert any(f"{venv_python} -m pip install -e {REPO_ROOT}" in line for line in log_lines)
        assert f"dotcli path: {venv_dir}/bin/dotcli" in result.stdout
        assert f"dotcli on PATH: {local_dotcli}" in result.stdout
        assert f"Manpage: {installed_manpage}" in result.stdout
        assert "Verify with:" in result.stdout
        assert installed_manpage.exists()
        assert ".TH DOTCLI 1" in installed_manpage.read_text(encoding="utf-8")
        assert local_dotcli.is_symlink()
        assert local_dotcli.resolve() == venv_dir / "bin" / "dotcli"
        assert local_dotcli_web.is_symlink()
        assert local_dotcli_web.resolve() == venv_dir / "bin" / "dotcli-web"


def test_install_script_fails_when_pip_install_fails(tmp_path):
    tools_dir = tmp_path / "tools"
    venv_dir = REPO_ROOT / ".venv"
    log_path = tmp_path / "python.log"
    tools_dir.mkdir()

    fake_python = tools_dir / "python3"

    _write_executable(
        fake_python,
        f"""#!/usr/bin/env zsh
print -r -- "$0 $@" >> "{log_path}"
if [[ "$1" == "-m" && "$2" == "venv" ]]; then
  mkdir -p "$3/bin"
  cat > "$3/bin/python" <<'EOF'
#!/usr/bin/env zsh
print -r -- "$0 $@" >> "{log_path}"
if [[ "$1" == "-m" && "$2" == "pip" && "$3" == "--version" ]]; then
  print -r -- "pip 25.0 from fake-venv"
  exit 0
fi
if [[ "$1" == "-m" && "$2" == "pip" && "$3" == "install" ]]; then
  exit 23
fi
print -u2 -- "unexpected venv python args: $@"
exit 1
EOF
  chmod +x "$3/bin/python"
  exit 0
fi
print -u2 -- "unexpected python args: $@"
exit 1
""",
    )

    env = os.environ.copy()
    env["PATH"] = f"{tools_dir}:{env['PATH']}"

    with _isolated_repo_venv():
        result = subprocess.run(
            ["/usr/bin/env", "zsh", str(SCRIPT)],
            cwd=REPO_ROOT,
            env=env,
            text=True,
            capture_output=True,
        )

    assert result.returncode == 23
    assert any(f"{fake_python} -m venv" in line and str(venv_dir) in line for line in log_path.read_text(encoding="utf-8").splitlines())
    assert "Installing runtime dependencies with:" in result.stdout


def test_install_script_repairs_invalid_existing_venv(tmp_path):
    tools_dir = tmp_path / "tools"
    log_path = tmp_path / "python.log"
    tools_dir.mkdir()

    fake_python = tools_dir / "python3"
    repo_venv = REPO_ROOT / ".venv"

    _write_executable(
        fake_python,
        f"""#!/usr/bin/env zsh
print -r -- "$0 $@" >> "{log_path}"
if [[ "$1" == "-m" && "$2" == "venv" ]]; then
  if [[ "$3" == "--clear" ]]; then
    _write_venv_dir="$4"
  else
    _write_venv_dir="$3"
  fi
  mkdir -p "$_write_venv_dir/bin"
  cat > "$_write_venv_dir/bin/python" <<'EOF'
#!/usr/bin/env zsh
print -r -- "$0 $@" >> "{log_path}"
if [[ "$1" == "-c" ]]; then
  exit 0
fi
if [[ "$1" == "-m" && "$2" == "pip" && "$3" == "--version" ]]; then
  print -r -- "pip 25.0 from fake-venv"
  exit 0
fi
if [[ "$1" == "-m" && "$2" == "pip" && "$3" == "install" ]]; then
  exit 0
fi
print -u2 -- "unexpected venv python args: $@"
exit 1
EOF
  chmod +x "$_write_venv_dir/bin/python"
  exit 0
fi
print -u2 -- "unexpected python args: $@"
exit 1
""",
    )

    env = os.environ.copy()
    env["PATH"] = f"{tools_dir}:{env['PATH']}"

    with _isolated_repo_venv():
        repo_venv.mkdir()
        (repo_venv / "bin").mkdir()
        _write_fake_venv_python(repo_venv / "bin" / "python", log_path, validate_exit_code=1)

        result = subprocess.run(
            ["/usr/bin/env", "zsh", str(SCRIPT)],
            cwd=REPO_ROOT,
            env=env,
            text=True,
            capture_output=True,
            check=True,
        )

    log_lines = log_path.read_text(encoding="utf-8").splitlines()
    assert any(f"{fake_python} -m venv --clear" in line and str(repo_venv) in line for line in log_lines)
    assert f"Repairing virtual environment at:" in result.stdout
    assert f"dotcli path: {repo_venv}/bin/dotcli" in result.stdout
