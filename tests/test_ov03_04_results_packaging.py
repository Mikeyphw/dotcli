from __future__ import annotations

import os
import site
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import tomllib

from dotcli.cli import interaction
from dotcli.cli.dispatch import handle_git_command, handle_rsync_command
from dotcli.cli.entrypoint import dispatch_parsed_args
from dotcli.cli.ops import dispatch_ops_command
from dotcli.errors import ExternalServiceError, ValidationError
from dotcli.results import NOT_HANDLED, OperationResult
from dotcli.services import completions
from dotcli.services import git as git_service
from dotcli.services import rsync as rsync_service
from dotcli.services.hosts import load_hosts_manifest

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_ops_dispatch_uses_explicit_not_handled_sentinel() -> None:
    args = SimpleNamespace(command="unknown")
    result = dispatch_ops_command(
        args,
        parser_bundle=SimpleNamespace(),
        run_web_server_fn=Mock(),
        rsync_sync_main_fn=Mock(),
        rsync_exec_main_fn=Mock(),
        git_push_main_fn=Mock(),
        git_pull_main_fn=Mock(),
        git_status_main_fn=Mock(),
        resolve_conflicts_main_fn=Mock(),
    )
    assert result is NOT_HANDLED


def test_entrypoint_does_not_fall_through_when_operation_succeeds_with_none() -> None:
    parser = Mock()
    bundle = SimpleNamespace(
        parser=parser,
        host_parser=Mock(),
        symlinks_parser=Mock(),
        rsync_parser=Mock(),
        git_parser=Mock(),
        completion_parser=Mock(),
        bin_parser=Mock(),
        tool_parser=Mock(),
        zsh_parser=Mock(),
        alias_parser=Mock(),
        env_parser=Mock(),
        function_parser=Mock(),
    )
    bindings = SimpleNamespace(
        dispatch_ops_command=Mock(return_value=None),
        run_web_server=Mock(),
        rsync_sync_main=Mock(),
        rsync_exec_main=Mock(),
        git_push_main=Mock(),
        git_pull_main=Mock(),
        git_status_main=Mock(),
        resolve_conflicts_main=Mock(),
    )
    args = SimpleNamespace(command="rsync")
    result = dispatch_parsed_args(
        args, parser_bundle=bundle, console=Mock(), bindings=bindings
    )
    assert result is None
    parser.print_help.assert_not_called()


def test_rsync_dispatch_propagates_failed_result() -> None:
    args = SimpleNamespace(rsync_command="sync")
    result = handle_rsync_command(
        args,
        parser=Mock(),
        rsync_sync_main_fn=lambda _args: OperationResult.failure(
            "partial", successes=("a",), failures=("b",)
        ),
        rsync_exec_main_fn=Mock(),
    )
    assert result == 5


def test_git_dispatch_propagates_failed_result() -> None:
    args = SimpleNamespace(git_command="push")
    result = handle_git_command(
        args,
        parser=Mock(),
        git_push_main_fn=lambda _args: OperationResult.failure(
            "partial", successes=("local",), failures=("remote",)
        ),
        git_pull_main_fn=Mock(),
        git_status_main_fn=Mock(),
        resolve_conflicts_main_fn=Mock(),
    )
    assert result == 5


def test_service_false_is_external_failure(monkeypatch) -> None:
    monkeypatch.setattr(git_service.legacy_git, "git_status", lambda **kwargs: False)
    with pytest.raises(ExternalServiceError):
        git_service.git_status()

    monkeypatch.setattr(
        rsync_service.legacy_rsync,
        "rsync_sync",
        lambda host, dry_run=False, verbose=False: False,
    )
    with pytest.raises(ExternalServiceError):
        rsync_service.rsync_sync("host1")


def test_internal_type_error_is_not_misclassified(monkeypatch) -> None:
    def programmer_bug(*args, **kwargs):
        raise TypeError("unexpected keyword argument")

    monkeypatch.setattr(
        completions.legacy_completions, "completion_rows", programmer_bug
    )
    with pytest.raises(TypeError, match="unexpected keyword"):
        completions.completion_rows()


def test_guarded_translates_value_error_but_not_type_error() -> None:
    with pytest.raises(ValidationError, match="bad input"):
        interaction.guarded(lambda: (_ for _ in ()).throw(ValueError("bad input")))

    with pytest.raises(TypeError, match="programmer bug"):
        interaction.guarded(lambda: (_ for _ in ()).throw(TypeError("programmer bug")))


def test_prune_partial_failure_is_failed_result(monkeypatch, tmp_path: Path) -> None:
    good = tmp_path / "good.bak"
    bad = tmp_path / "bad.bak"
    good.write_text("good", encoding="utf-8")
    bad.write_text("bad", encoding="utf-8")
    original_unlink = Path.unlink

    def fake_unlink(path: Path, *args, **kwargs):
        if path == bad:
            raise OSError("denied")
        return original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", fake_unlink)
    result = interaction.prune_backups(tmp_path, quiet=True)
    assert result.ok is False
    assert len(result.successes) == 1
    assert len(result.failures) == 1
    assert not good.exists()
    assert bad.exists()


def test_pyproject_declares_complete_dev_tooling() -> None:
    data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    deps = data["project"]["optional-dependencies"]["dev"]
    names = {
        item.split("<", 1)[0].split(">", 1)[0].split("=", 1)[0].lower() for item in deps
    }
    assert {"pytest", "black", "flake8", "isort", "httpx", "build"} <= names


def test_malformed_hosts_yaml_is_typed_validation_error(tmp_path: Path) -> None:
    hosts = tmp_path / "hosts.yaml"
    hosts.write_text("host: [\n", encoding="utf-8")
    with pytest.raises(ValidationError, match="Invalid hosts config"):
        load_hosts_manifest(hosts, [])


def test_non_mapping_hosts_yaml_is_typed_validation_error(tmp_path: Path) -> None:
    hosts = tmp_path / "hosts.yaml"
    hosts.write_text("- host1\n", encoding="utf-8")
    with pytest.raises(ValidationError, match="Invalid hosts config"):
        load_hosts_manifest(hosts, [])


def test_repository_root_can_be_explicit(monkeypatch, tmp_path: Path) -> None:
    from dotcli import paths

    repo = tmp_path / "custom-repo"
    (repo / "dotfiles").mkdir(parents=True)
    monkeypatch.setenv("DOTCLI_REPO_ROOT", str(repo))
    assert paths.repository_root(require=True) == repo.resolve()


def test_repository_root_fails_clearly_without_managed_repo(
    monkeypatch, tmp_path: Path
) -> None:
    from dotcli import paths

    missing = tmp_path / "wheel-install-location"
    monkeypatch.setenv("DOTCLI_REPO_ROOT", str(missing))
    with pytest.raises(RuntimeError, match="DOTCLI_REPO_ROOT"):
        paths.repository_root(require=True)


def test_generated_shell_context_uses_explicit_repo_root(
    monkeypatch, tmp_path: Path
) -> None:
    from dotcli import zsh

    repo = tmp_path / "repo"
    dotfiles = repo / "dotfiles"
    dotfiles.mkdir(parents=True)
    monkeypatch.setenv("DOTCLI_REPO_ROOT", str(repo))
    monkeypatch.setattr(
        zsh,
        "_load_hosts_config",
        lambda: {"host1": {"enabled": True, "home": "/home/u"}},
    )
    lines = zsh._render_generated_shell_context(
        "host1", "user", {"common": {}, "hosts": {}}
    )
    assert any(f"DOTCLI_REPO_ROOT={repo}" in line for line in lines)


def test_wheel_can_be_built_and_imported_outside_checkout(tmp_path: Path) -> None:
    wheel_dir = tmp_path / "wheelhouse"
    wheel_dir.mkdir()
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "wheel",
            ".",
            "--no-deps",
            "--no-build-isolation",
            "-w",
            str(wheel_dir),
        ],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    wheel = next(wheel_dir.glob("dotcli-*.whl"))
    venv = tmp_path / "venv"
    subprocess.run(
        [sys.executable, "-m", "venv", "--system-site-packages", str(venv)], check=True
    )
    py = venv / "bin" / "python"
    subprocess.run(
        [str(py), "-m", "pip", "install", "--no-deps", "--force-reinstall", str(wheel)],
        check=True,
        capture_output=True,
        text=True,
    )
    outside = tmp_path / "outside"
    outside.mkdir()
    dependency_paths = os.pathsep.join(site.getsitepackages())
    proc = subprocess.run(
        [str(py), "-m", "dotcli", "--help"],
        cwd=outside,
        check=True,
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "DOTCLI_REPO_ROOT": str(tmp_path / "missing-repo"),
            "PYTHONPATH": dependency_paths,
        },
    )
    assert "usage:" in proc.stdout.lower()

    imported = subprocess.run(
        [str(py), "-c", "import dotcli; print(dotcli.__file__)"],
        cwd=outside,
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONPATH": dependency_paths},
    )
    installed = Path(imported.stdout.strip()).resolve()
    assert installed.is_relative_to(venv.resolve())
    assert "site-packages" in installed.parts


def test_sdist_builds_with_declared_backend(tmp_path: Path, monkeypatch) -> None:
    from setuptools import build_meta

    output = tmp_path / "sdist"
    output.mkdir()
    monkeypatch.chdir(REPO_ROOT)
    name = build_meta.build_sdist(str(output))
    archive = output / name
    assert archive.is_file()
    assert archive.suffixes[-2:] == [".tar", ".gz"]
