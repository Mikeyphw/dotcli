import os
import shlex
import shutil
import stat
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "install.sh"
BASH = shutil.which("bash") or "/bin/bash"


def _write_executable(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def _fake_venv_python_script(log_path: Path, validate_exit_code: int = 0) -> str:
    return "\n".join(
        [
            f"#!{BASH}",
            f'printf \'%s\\n\' "$0 $@" >> "{log_path}"',
            'if [[ "$1" == "-c" ]]; then',
            f"  exit {validate_exit_code}",
            "fi",
            'if [[ "$1" == "-m" && "$2" == "pip" && "$3" == "--version" ]]; then',
            "  printf '%s\\n' \"pip 25.0 from fake-venv\"",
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
            "printf '%s\\n' \"unexpected venv python args: $*\" >&2",
            "exit 1",
            "",
        ]
    )


def _write_fake_venv_python(
    path: Path, log_path: Path, validate_exit_code: int = 0
) -> None:
    _write_executable(
        path, _fake_venv_python_script(log_path, validate_exit_code=validate_exit_code)
    )


def _fake_python3_script(log_path: Path, home_dir: Path) -> str:
    venv_python_script = _fake_venv_python_script(log_path).splitlines()
    lines = [
        f"#!{BASH}",
        f'printf \'%s\\n\' "$0 $@" >> "{log_path}"',
        'if [[ "$1" == "-I" && "$2" == "-B" && "$3" == "-c" ]]; then',
        f'exec {shlex.quote(sys.executable)} "$@"',
        'fi',
        'if [[ "$1" == "-m" && "$2" == "venv" ]]; then',
        '  if [[ "$3" == "--clear" ]]; then',
        '    _venv_dir="$4"',
        "  else",
        '    _venv_dir="$3"',
        "  fi",
        '  mkdir -p "$_venv_dir/bin"',
        '  printf "home = /usr/bin\\n" > "$_venv_dir/pyvenv.cfg"',
        "  cat > \"$_venv_dir/bin/python\" <<'EOF'",
        *venv_python_script,
        "EOF",
        '  chmod +x "$_venv_dir/bin/python"',
        "  exit 0",
        "fi",
        "printf '%s\\n' \"unexpected python args: $*\" >&2",
        "exit 1",
        "",
    ]
    return "\n".join(lines)


def _write_fake_python3(path: Path, log_path: Path, home_dir: Path) -> None:
    _write_executable(path, _fake_python3_script(log_path, home_dir))


def _test_path(tools_dir: Path) -> str:
    return f"{tools_dir}:{os.environ.get('PATH', os.defpath)}"


@contextmanager
def _isolated_default_venv(home_dir: Path):
    venv_dir = home_dir / ".local" / "share" / "dotcli" / "venv"
    yield venv_dir


def test_install_script_success_with_fake_tools(tmp_path):
    tools_dir = tmp_path / "tools"
    home_dir = tmp_path / "home"
    log_path = tmp_path / "install.log"
    tools_dir.mkdir(parents=True)
    home_dir.mkdir(parents=True)

    fake_python = tools_dir / "python3"
    _write_fake_python3(fake_python, log_path, home_dir)

    env = {
        "PATH": _test_path(tools_dir),
        "HOME": str(home_dir),
        "PYTHON": str(fake_python),
    }

    with _isolated_default_venv(home_dir) as venv_dir:
        result = subprocess.run(
            [BASH, str(SCRIPT)],
            cwd=REPO_ROOT,
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )
        assert result.returncode == 0, (result.stdout + "\n" + result.stderr)

    log_lines = log_path.read_text(encoding="utf-8").splitlines()
    log_text = " ".join(line.strip() for line in log_lines)
    installed_manpage = venv_dir / "share" / "man" / "man1" / "dotcli.1"
    venv_python = venv_dir / "bin" / "python"
    local_bin_dir = home_dir / ".local" / "bin"
    dotcli_shim = local_bin_dir / "dotcli"
    dotcli_web_shim = local_bin_dir / "dotcli-web"

    assert f"{fake_python} -m venv {venv_dir}" in log_text
    assert f"{venv_python} -m pip install --upgrade pip" in log_text
    assert f"{venv_python} -m pip install -e ." in log_text
    assert f"{venv_python} -m dotcli --help" in log_text
    assert "Poetry" not in result.stdout
    assert f"Shim dir:     {local_bin_dir}" in result.stdout
    assert installed_manpage.exists()
    assert ".TH DOTCLI 1" in installed_manpage.read_text(encoding="utf-8")
    assert dotcli_shim.is_file()
    assert os.access(dotcli_shim, os.X_OK)
    assert f'exec {venv_python} -m dotcli "$@"' in dotcli_shim.read_text(
        encoding="utf-8"
    )
    assert dotcli_web_shim.is_file()
    assert os.access(dotcli_web_shim, os.X_OK)
    assert f'exec {venv_python} -m dotcli.web.server "$@"' in dotcli_web_shim.read_text(
        encoding="utf-8"
    )


def test_install_script_repairs_invalid_existing_venv(tmp_path):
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
    }

    with _isolated_default_venv(home_dir) as venv_dir:
        venv_dir.mkdir(parents=True)
        (venv_dir / "bin").mkdir()
        (venv_dir / "pyvenv.cfg").write_text("home = /usr/bin\n")
        _write_fake_venv_python(
            venv_dir / "bin" / "python", log_path, validate_exit_code=1
        )

        result = subprocess.run(
            [BASH, str(SCRIPT)],
            cwd=REPO_ROOT,
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )
        assert result.returncode == 0, (result.stdout + "\n" + result.stderr)

    log_lines = log_path.read_text(encoding="utf-8").splitlines()
    log_text = " ".join(line.strip() for line in log_lines)
    assert f"{fake_python} -m venv {venv_dir}" in log_text
    assert "--clear" not in log_text
    assert list(venv_dir.parent.glob("venv.previous.*/environment/bin/python"))
    assert "Preserving existing virtual environment before replacement:" in result.stderr


def test_install_script_termux_base_install_does_not_force_web(tmp_path):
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
        "TERMUX_VERSION": "1",
        "PYTHON": str(fake_python),
    }

    with _isolated_default_venv(home_dir):
        result = subprocess.run(
            [BASH, str(SCRIPT)],
            cwd=REPO_ROOT,
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )
        assert result.returncode == 0, (result.stdout + "\n" + result.stderr)

    log_lines = log_path.read_text(encoding="utf-8").splitlines()
    log_text = " ".join(line.strip() for line in log_lines)
    assert "poetry" not in log_text.lower()
    assert "-m pip install -e ." in log_text
    assert (
        "--extra-index-url https://eutalix.github.io/android-pydantic-core/"
        not in log_text
    )
    assert "pydantic==2.12.5" not in log_text
    assert "pydantic-core==2.41.5" not in log_text
    assert "Termux / Android" in result.stdout


def _run_installer_for_matrix(tmp_path, *args, termux=False):
    tools_dir = tmp_path / "tools"
    home_dir = tmp_path / "home"
    log_path = tmp_path / "install.log"
    tools_dir.mkdir(parents=True)
    home_dir.mkdir(parents=True)
    fake_python = tools_dir / "python3"
    _write_fake_python3(fake_python, log_path, home_dir)
    env = {
        "PATH": _test_path(tools_dir),
        "HOME": str(home_dir),
        "PYTHON": str(fake_python),
    }
    if termux:
        env["TERMUX_VERSION"] = "1"
    result = subprocess.run(
        [BASH, str(SCRIPT), *args],
        cwd=REPO_ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, (result.stdout + "\n" + result.stderr)
    return " ".join(log_path.read_text(encoding="utf-8").splitlines())


def test_install_extra_matrix_non_termux(tmp_path):
    base = _run_installer_for_matrix(tmp_path / "base")
    assert "-m pip install -e ." in base
    assert ".[web]" not in base
    assert ".[dev]" not in base

    web = _run_installer_for_matrix(tmp_path / "web", "--with-web")
    assert "-m pip install -e .[web]" in web

    dev = _run_installer_for_matrix(tmp_path / "dev", "--dev")
    assert "-m pip install -e .[dev]" in dev

    both = _run_installer_for_matrix(tmp_path / "both", "--all-extras")
    assert "-m pip install -e .[web,dev]" in both


def test_install_extra_matrix_termux_only_uses_special_lane_when_web_requested(
    tmp_path,
):
    base = _run_installer_for_matrix(tmp_path / "base", termux=True)
    assert "--extra-index-url" not in base

    dev = _run_installer_for_matrix(tmp_path / "dev", "--dev", termux=True)
    assert "-m pip install -e .[dev]" in dev
    assert "--extra-index-url" not in dev

    web = _run_installer_for_matrix(tmp_path / "web", "--with-web", termux=True)
    assert "-m pip install -e ." in web
    assert "--extra-index-url https://eutalix.github.io/android-pydantic-core/" in web
    assert "pydantic==2.12.5" in web

    both = _run_installer_for_matrix(tmp_path / "both", "--all-extras", termux=True)
    assert "-m pip install -e .[dev]" in both
    assert "--extra-index-url https://eutalix.github.io/android-pydantic-core/" in both


def test_stabilization_installer_refuses_unowned_force_directory(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    payload = home / "unrelated"
    payload.write_text("preserve")
    result = subprocess.run([BASH, str(SCRIPT), "--force", "--venv-dir", str(home)], cwd=REPO_ROOT, env={**os.environ, "HOME": str(home)}, text=True, capture_output=True)
    assert result.returncode != 0
    assert payload.read_text() == "preserve"
    assert "Refusing" in result.stderr


# The real installer must succeed even when Android refuses hard links.
def test_install_script_without_hardlinks(tmp_path):
    tools = tmp_path / "tools"
    home = tmp_path / "home"
    tools.mkdir()
    home.mkdir()
    log = tmp_path / "install.log"
    forbidden = tmp_path / "link-attempt"
    script = _fake_python3_script(log, home)
    marker = f'exec {shlex.quote(sys.executable)} "$@"'
    assert marker in script
    denied = "import errno,os,sys; os.link=lambda *a,**k: (_ for _ in ()).throw(PermissionError(errno.EACCES,os.strerror(errno.EACCES))); source=sys.argv.pop(1); exec(compile(source, '<publisher>', 'exec'))"
    script = script.replace(marker, f'exec {shlex.quote(sys.executable)} -I -B -c {shlex.quote(denied)} "$4" "$5"')
    _write_executable(tools / "python3", script)
    _write_executable(tools / "ln", f"#!{BASH}\n: > {shlex.quote(str(forbidden))}\n"
                      "printf 'Operation not permitted\\n' >&2\nexit 1\n")
    env = {"PATH": _test_path(tools), "HOME": str(home), "PYTHON": str(tools / "python3")}
    args = [BASH, str(SCRIPT), "--no-modify-shell"]
    result = subprocess.run(args, env=env, cwd=REPO_ROOT, text=True, capture_output=True)
    assert result.returncode == 0, result.stdout + "\n" + result.stderr
    assert not forbidden.exists()
    assert not list((home / ".local/bin").glob(".dotcli-shim-*"))
    for name in ("dotcli", "dotcli-web"):
        shim = home / ".local" / "bin" / name
        assert shim.is_file() and stat.S_IMODE(shim.stat().st_mode) == 0o700
        assert not shim.is_symlink()
        cmd = subprocess.run([BASH, str(shim), "--help"], env=env, text=True, capture_output=True)
        assert cmd.returncode == 0, cmd.stderr
    before = (home / ".local/bin/dotcli").stat().st_ino
    again = subprocess.run(args, env=env, cwd=REPO_ROOT, text=True, capture_output=True)
    assert again.returncode == 0, again.stdout + "\n" + again.stderr
    assert (home / ".local/bin/dotcli").stat().st_ino == before
    assert not forbidden.exists()


def test_installer_refuses_publication_collision(tmp_path):
    tools = tmp_path / "tools"
    home = tmp_path / "home"
    tools.mkdir()
    home.mkdir()
    log = tmp_path / "install.log"
    foreign = tmp_path / "unrelated"
    foreign.write_text("preserve me")
    fake = tools / "python3"
    script = _fake_python3_script(log, home)
    marker = f'exec {shlex.quote(sys.executable)} "$@"'
    assert marker in script
    # Inject a race after the Bash ownership preflight but before exclusive open.
    inject = "import os,sys; os.symlink(sys.argv[1],sys.argv[2])"
    script = script.replace(marker,
                            f'{shlex.quote(sys.executable)} -I -B -c {shlex.quote(inject)} '
                            f'{shlex.quote(str(foreign))} "$5" || exit $?\n' + marker)
    _write_executable(fake, script)
    result = subprocess.run([BASH, str(SCRIPT), "--no-modify-shell"], cwd=REPO_ROOT,
                            env={"PATH": _test_path(tools), "HOME": str(home), "PYTHON": str(fake)},
                            text=True, capture_output=True)
    assert result.returncode != 0
    shim = home / ".local/bin/dotcli"
    assert shim.is_symlink() and shim.resolve() == foreign
    assert foreign.read_text() == "preserve me"
    assert not list(shim.parent.glob(".dotcli-shim-*"))
    assert "Could not create command atomically:" in result.stderr
    assert "Failed to publish command shim:" in result.stderr


def test_installer_fails_closed_and_restores_venv_without_atomic_publish(tmp_path):
    tools = tmp_path / "tools"
    home = tmp_path / "home"
    tools.mkdir()
    home.mkdir()
    log = tmp_path / "install.log"
    fake = tools / "python3"
    script = _fake_python3_script(log, home)
    marker = f'exec {shlex.quote(sys.executable)} "$@"'
    assert marker in script
    unavailable = (
        "import ctypes,errno,os,sys; ctypes.CDLL=lambda *a,**k: object(); "
        "os.link=lambda *a,**k: (_ for _ in ()).throw(PermissionError(errno.EACCES,os.strerror(errno.EACCES))); "
        "source=sys.argv.pop(1); exec(compile(source, '<publisher>', 'exec'))"
    )
    script = script.replace(marker, f'exec {shlex.quote(sys.executable)} -I -B -c {shlex.quote(unavailable)} "$4" "$5"')
    _write_executable(fake, script)
    with _isolated_default_venv(home) as venv:
        (venv / "bin").mkdir(parents=True)
        (venv / "pyvenv.cfg").write_text("home = /usr/bin\n")
        _write_fake_venv_python(venv / "bin/python", log)
        keep = venv / "keep-me"
        keep.write_text("previous environment")
        inode = keep.stat().st_ino
        result = subprocess.run([BASH, str(SCRIPT), "--force", "--no-modify-shell"], cwd=REPO_ROOT,
                                env={"PATH": _test_path(tools), "HOME": str(home), "PYTHON": str(fake)},
                                text=True, capture_output=True)
        assert result.returncode != 0
        assert "Could not create command atomically:" in result.stderr
        assert "Restored previous virtual environment." in result.stderr
        assert keep.read_text() == "previous environment" and keep.stat().st_ino == inode
        assert not (home / ".local/bin/dotcli").exists()
        assert not list((home / ".local/bin").glob(".dotcli-shim-*"))
