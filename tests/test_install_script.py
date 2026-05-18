import os
import stat
import subprocess
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "install-dotcli.zsh"


def _write_executable(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def test_install_script_success_with_fake_tools(tmp_path):
    tools_dir = tmp_path / "tools"
    user_base = tmp_path / "user-base"
    log_path = tmp_path / "python.log"
    tools_dir.mkdir()
    user_base.mkdir()

    fake_python = tools_dir / "python3"

    _write_executable(
        fake_python,
        f"""#!/usr/bin/env zsh
print -r -- "$@" >> "{log_path}"
if [[ "$1" == "-m" && "$2" == "pip" && "$3" == "--version" ]]; then
  print -r -- "pip 25.0 from fake"
  exit 0
fi
if [[ "$1" == "-m" && "$2" == "pip" && "$3" == "install" ]]; then
  exit 0
fi
if [[ "$1" == "-m" && "$2" == "site" && "$3" == "--user-base" ]]; then
  print -r -- "{user_base}"
  exit 0
fi
print -u2 -- "unexpected python args: $@"
exit 1
""",
    )

    env = os.environ.copy()
    env["PATH"] = f"{tools_dir}:{env['PATH']}"

    result = subprocess.run(
        ["/usr/bin/env", "zsh", str(SCRIPT)],
        cwd=REPO_ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=True,
    )

    log_lines = log_path.read_text(encoding="utf-8").splitlines()
    installed_manpage = user_base / "share" / "man" / "man1" / "dotcli.1"
    assert any("-m pip --version" in line for line in log_lines)
    assert any("-m pip install --user rich>=10.0.0 ruamel.yaml>=0.18.0 json5>=0.9.0" in line for line in log_lines)
    assert any(f"-m pip install --user -e {REPO_ROOT}" in line for line in log_lines)
    assert f"dotcli path: {user_base}/bin/dotcli" in result.stdout
    assert f"Manpage: {installed_manpage}" in result.stdout
    assert "Verify with:" in result.stdout
    assert installed_manpage.exists()
    assert ".TH DOTCLI 1" in installed_manpage.read_text(encoding="utf-8")


def test_install_script_fails_when_pip_install_fails(tmp_path):
    tools_dir = tmp_path / "tools"
    user_base = tmp_path / "user-base"
    tools_dir.mkdir()
    user_base.mkdir()

    fake_python = tools_dir / "python3"

    _write_executable(
        fake_python,
        f"""#!/usr/bin/env zsh
if [[ "$1" == "-m" && "$2" == "pip" && "$3" == "--version" ]]; then
  print -r -- "pip 25.0 from fake"
  exit 0
fi
if [[ "$1" == "-m" && "$2" == "pip" && "$3" == "install" ]]; then
  exit 23
fi
if [[ "$1" == "-m" && "$2" == "site" && "$3" == "--user-base" ]]; then
print -r -- "{user_base}"
  exit 0
fi
""",
    )

    env = os.environ.copy()
    env["PATH"] = f"{tools_dir}:{env['PATH']}"

    result = subprocess.run(
        ["/usr/bin/env", "zsh", str(SCRIPT)],
        cwd=REPO_ROOT,
        env=env,
        text=True,
        capture_output=True,
    )

    assert result.returncode == 23
    assert "Installing runtime dependencies with:" in result.stdout
