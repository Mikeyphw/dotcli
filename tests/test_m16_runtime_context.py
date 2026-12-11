"""M16 runtime binding, isolation, child execution and Web propagation."""

import asyncio
import json
import os
import sys
import threading
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from dotcli import paths
from dotcli.cancellation import run_cancellable
from dotcli.errors import ValidationError
from dotcli.host_resolution import get_host
from dotcli.runtime_context import RuntimeContext, current_runtime, runtime_scope
from dotcli.transaction_journal import journal_root
from dotcli.web.operations_stream import OperationStreamManager


def context(root: Path, name: str) -> RuntimeContext:
    home = root / name / "home"
    repo = root / name / "repo"
    (repo / "dotfiles/bin").mkdir(parents=True)
    home.mkdir(parents=True)
    return RuntimeContext.capture(
        {
            "HOME": str(home),
            "DOTCLI_REPO_ROOT": str(repo),
            "DOTCLI_HOST": name,
            "DOTCLI_SHELL_CONTEXT": "user",
            "DOTCLI_CONFIG_FILE": f"{name}.yaml",
        }
    )


def test_capture_precedence_is_immutable_and_has_no_side_effects(tmp_path, monkeypatch):
    before = dict(os.environ)
    home = tmp_path / "home"
    captured = RuntimeContext.capture(
        {
            "HOME": str(home),
            "DOTFILES": "~/managed/dotfiles",
            "XDG_STATE_HOME": "~/state",
            "DOTCLI_CONFIG_FILE": "custom.yml",
            "DOTCLI_HOST": "host1",
            "DOTCLI_SECRET_KEY": "never retained",
        }
    )
    assert captured.repository == home / "managed"
    assert captured.dotfiles == home / "managed/dotfiles"
    assert captured.state == home / "state/dotcli"
    assert captured.config_filename == "custom.yml"
    assert "never retained" not in repr(captured)
    assert not home.exists()
    assert dict(os.environ) == before
    with pytest.raises(FrozenInstanceError):
        captured.home = tmp_path
    with pytest.raises(ValueError):
        RuntimeContext.capture(
            {"HOME": str(home), "DOTCLI_CONFIG_FILE": "../unsafe.yaml"}
        )
    with pytest.raises(ValueError):
        RuntimeContext(Path("relative"), home, home, home / "dotcli")


def test_nested_scopes_restore_on_failure_and_ignore_environment_drift(
    tmp_path, monkeypatch
):
    a, b = context(tmp_path, "alpha"), context(tmp_path, "beta")
    assert current_runtime() is None
    with runtime_scope(a):
        monkeypatch.setenv("DOTFILES", str(tmp_path / "unexpected"))
        monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "unexpected-state"))
        monkeypatch.setenv("DOTCLI_HOST", "unexpected")
        assert paths.config_file() == a.dotfiles / "bin/alpha.yaml"
        assert journal_root() == a.state / "transactions"
        assert paths.generated_shell_dir() == a.home / ".config/dotcli/generated/zsh"
        assert paths.repository_root(require=True) == a.repository
        assert get_host() == "alpha"
        with pytest.raises(RuntimeError, match="fixture"), runtime_scope(b):
            assert paths.config_file() == b.dotfiles / "bin/beta.yaml"
            assert get_host() == "beta"
            raise RuntimeError("fixture")
        assert current_runtime() == a
        assert paths.config_file() == a.dotfiles / "bin/alpha.yaml"
    assert current_runtime() is None


def test_concurrent_async_tasks_never_exchange_runtime_paths(tmp_path):
    a, b = context(tmp_path, "alpha"), context(tmp_path, "beta")

    async def exercise():
        ready = asyncio.Event()
        count = 0

        async def worker(ctx):
            nonlocal count
            with runtime_scope(ctx):
                count += 1
                if count == 2:
                    ready.set()
                await asyncio.wait_for(ready.wait(), timeout=5)
                return paths.config_file(), journal_root(), get_host()

        return await asyncio.gather(worker(a), worker(b))

    assert asyncio.run(exercise()) == [
        (a.dotfiles / "bin/alpha.yaml", a.state / "transactions", "alpha"),
        (b.dotfiles / "bin/beta.yaml", b.state / "transactions", "beta"),
    ]


def test_real_child_receives_context_without_mutating_parent(tmp_path, monkeypatch):
    a = context(tmp_path, "alpha")
    monkeypatch.setenv("DOTCLI_HOST", "ambient")
    before = dict(os.environ)
    with runtime_scope(a):
        result = run_cancellable(
            [
                sys.executable,
                "-c",
                "import os,json; print(json.dumps({k:os.environ[k] for k in ['HOME','DOTFILES','DOTCLI_REPO_ROOT','XDG_STATE_HOME','DOTCLI_CONFIG_FILE','DOTCLI_HOST','TEST_EXTRA']}))",
            ],
            mutating=False,
            capture_output=True,
            check=True,
            text=True,
            env={**os.environ, "TEST_EXTRA": "kept"},
        )
    assert json.loads(result.stdout) == {
        "HOME": str(a.home),
        "DOTFILES": str(a.dotfiles),
        "DOTCLI_REPO_ROOT": str(a.repository),
        "XDG_STATE_HOME": str(a.state.parent),
        "DOTCLI_CONFIG_FILE": "alpha.yaml",
        "DOTCLI_HOST": "alpha",
        "TEST_EXTRA": "kept",
    }
    assert dict(os.environ) == before


def test_bound_worker_receives_context_and_cannot_switch_managers(tmp_path):
    a, b = context(tmp_path, "alpha"), context(tmp_path, "beta")
    manager = OperationStreamManager(runtime=a)
    seen = []
    finished = threading.Event()

    def runner(emit):
        seen.append((current_runtime(), paths.config_file(), journal_root()))
        finished.set()
        raise ValueError("expected fixture failure")

    with runtime_scope(b), pytest.raises(ValidationError, match="different runtime"):
        manager.start_job(
            action="git-status",
            scope="local",
            dry_run=True,
            selected_hosts=["local"],
            runner=runner,
        )
    with runtime_scope(a):
        job = manager.start_job(
            action="git-status",
            scope="local",
            dry_run=True,
            selected_hosts=["local"],
            runner=runner,
        )
        assert finished.wait(5)
        list(manager.event_stream(job.job_id))
    assert seen == [(a, a.dotfiles / "bin/alpha.yaml", a.state / "transactions")]
    assert job.status == "error"
    from dotcli.state_storage import context_directory

    assert (context_directory(a, "web") / "operations-history.json").is_file()
    assert not (context_directory(b, "web") / "operations-history.json").exists()


def test_cli_and_web_share_bound_runtime(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from dotcli import __main__
    from dotcli.web.app import create_app
    from dotcli.web.state import resolve_runtime

    a, b = context(tmp_path, "alpha"), context(tmp_path, "beta")
    monkeypatch.delenv("DOTCLI_WEB_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("DOTCLI_WEB_ALLOW_REMOTE", raising=False)
    monkeypatch.setattr(__main__, "_main_impl", lambda: paths.config_file())
    assert __main__.main(context=a) == a.dotfiles / "bin/alpha.yaml"
    app_a, app_b = create_app(runtime_context=a), create_app(runtime_context=b)

    # Real ASGI route registration exercises both the request middleware and the
    # sync-handler thread pool, not a manually pre-bound route function.
    def observed():
        return {"path": str(paths.config_file()), "runtime": list(resolve_runtime())}

    for app in (app_a, app_b):
        app.add_api_route("/runtime-fixture", observed, methods=["GET"])
    monkeypatch.setenv("DOTCLI_HOST", "unexpected")
    for app, ctx, name in (
        (app_a, a, "alpha"),
        (app_b, b, "beta"),
        (app_a, a, "alpha"),
    ):
        with TestClient(
            app, base_url="http://localhost", client=("127.0.0.1", 50000)
        ) as client:
            result = client.get("/runtime-fixture")
            assert result.status_code == 200
            assert result.json() == {
                "path": str(ctx.dotfiles / f"bin/{name}.yaml"),
                "runtime": [name, "user"],
            }
    assert current_runtime() is None


def test_context_cannot_change_during_transaction(tmp_path):
    from dotcli.asset_transactions import FilesystemTransaction

    a, b = context(tmp_path, "alpha"), context(tmp_path, "beta")
    leaf = a.dotfiles / "fixture"
    with runtime_scope(a), FilesystemTransaction([leaf]) as transaction:
        with (
            pytest.raises(ValueError, match="active execution or transaction"),
            runtime_scope(b),
        ):
            pytest.fail("foreign context acquired active transaction")
        with runtime_scope(a):
            assert current_runtime() == a
        transaction.commit()
    assert current_runtime() is None
    assert not b.state.exists()


def test_actual_cli_and_web_host_discovery_are_bound(tmp_path, monkeypatch, capsys):
    from fastapi.testclient import TestClient

    from dotcli import __main__
    from dotcli.config_io import dump_yaml
    from dotcli.web.app import create_app

    a, b = context(tmp_path, "alpha"), context(tmp_path, "beta")
    for ctx, name in ((a, "alpha"), (b, "beta")):
        dump_yaml(
            ctx.dotfiles / "bin/hosts.yaml",
            {
                name: {
                    "user": f"only-{name}",
                    "ip": "127.0.0.1",
                    "port": 22,
                    "home": str(ctx.home),
                }
            },
        )
    monkeypatch.delenv("DOTCLI_WEB_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("DOTCLI_WEB_ALLOW_REMOTE", raising=False)
    monkeypatch.setenv("DOTCLI_HOST", "wrong")
    monkeypatch.setattr(sys, "argv", ["dotcli", "host", "list"])
    assert __main__.main(context=a) in (0, None)
    out = capsys.readouterr().out
    assert "only-alpha" in out and "only-beta" not in out
    for ctx, name, other in ((a, "alpha", "beta"), (b, "beta", "alpha")):
        with TestClient(
            create_app(runtime_context=ctx),
            base_url="http://localhost",
            client=("127.0.0.1", 50000),
        ) as client:
            response = client.get("/hosts")
            assert response.status_code == 200
            assert (
                f"only-{name}" in response.text and f"only-{other}" not in response.text
            )


def test_prompted_secret_is_scoped_and_redacted(tmp_path, monkeypatch):
    from dotcli import shell_assets
    from dotcli.web.security import redact_web_text

    a, b = context(tmp_path, "alpha"), context(tmp_path, "beta")
    monkeypatch.delenv(shell_assets.SECRET_KEY_ENV, raising=False)
    monkeypatch.setattr(
        shell_assets, "_interactive_secret_prompt_available", lambda: True
    )
    prompts = iter(["alpha-fixture-secret", "beta-fixture-secret"])
    monkeypatch.setattr(shell_assets.getpass, "getpass", lambda _: next(prompts))
    with runtime_scope(a):
        assert (
            shell_assets._ensure_secret_passphrase(a.dotfiles, operation="read")
            == "alpha-fixture-secret"
        )
        assert shell_assets._secret_passphrase_available()
        assert redact_web_text("data alpha-fixture-secret") == "data [redacted]"
        with runtime_scope(b):
            assert not shell_assets._secret_passphrase_available()
            assert (
                shell_assets._ensure_secret_passphrase(b.dotfiles, operation="read")
                == "beta-fixture-secret"
            )
        assert (
            shell_assets._ensure_secret_passphrase(a.dotfiles, operation="read")
            == "alpha-fixture-secret"
        )
    assert not shell_assets._secret_passphrase_available()
    assert shell_assets.SECRET_KEY_ENV not in os.environ


def test_reload_refuses_unserializable_explicit_runtime(tmp_path):
    from dotcli.web.server import run_web_server

    a = context(tmp_path, "alpha")
    with (
        runtime_scope(a),
        pytest.raises(ValidationError, match="match the process environment"),
    ):
        run_web_server(reload=True)
