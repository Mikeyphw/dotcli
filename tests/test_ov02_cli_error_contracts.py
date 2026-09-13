from __future__ import annotations

import os
import subprocess
import sys
from argparse import Namespace
from pathlib import Path

import pytest
from rich.console import Console

from dotcli.cli.dispatch import (
    DOCTOR_FAILURE_EXIT,
    doctor_issues_exit_code,
    doctor_rows_exit_code,
    handle_bin_command,
)
from dotcli.cli.interaction import open_in_editor, pick_or_prompt_name
from dotcli.errors import NotFoundError
from dotcli.version import get_version
from dotcli.web import server as web_server


REPO_ROOT = Path(__file__).resolve().parents[1]


def run_dotcli(*args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["DOTCLI_NONINTERACTIVE"] = "1"
    return subprocess.run(
        [sys.executable, "-m", "dotcli", *args],
        cwd=REPO_ROOT,
        env=env,
        text=True,
        capture_output=True,
        timeout=8,
        check=False,
    )


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (("bin", "doctor", "validmissing"), "Binary not found: validmissing"),
        (
            ("completion", "doctor", "validmissing"),
            "Completion not found: validmissing",
        ),
        (("tool", "doctor", "validmissing"), "Tool not found: validmissing"),
    ],
)
def test_named_doctors_fail_cleanly_without_traceback(args, expected):
    result = run_dotcli(*args)

    assert result.returncode == 3
    assert expected in result.stderr
    assert "Traceback" not in result.stdout + result.stderr


def test_named_bin_doctor_validates_target_before_deep_inventory():
    def forbidden_doctor(name=None):  # pragma: no cover - should never be called
        raise AssertionError("deep binary inventory should not run for missing names")

    with pytest.raises(NotFoundError, match="Binary not found: missing"):
        handle_bin_command(
            Namespace(bin_command="doctor", name="missing"),
            console=Console(record=True),
            parser=object(),
            resolve_runtime=lambda host, context: {"host": "host1"},
            render_table=lambda *args, **kwargs: None,
            render_kv_table=lambda *args, **kwargs: None,
            pick_or_prompt_name=lambda *args, **kwargs: None,
            run_fzf=lambda *args, **kwargs: None,
            run_fzf_multi=lambda *args, **kwargs: [],
            checklist_options=lambda *args, **kwargs: ([], {}),
            guarded=lambda fn, *args, **kwargs: fn(*args, **kwargs),
            open_in_editor=lambda path: None,
            default_interpreters=[],
            binary_rows_fn=lambda **kwargs: [],
            binary_names_fn=lambda: ["other"],
            show_binary_fn=lambda name: {},
            add_binary_fn=lambda *args, **kwargs: {},
            import_binary_fn=lambda *args, **kwargs: {},
            edit_binary_targets_fn=lambda *args, **kwargs: [],
            remove_binary_fn=lambda name: {},
            move_binary_fn=lambda *args, **kwargs: {},
            rename_binary_fn=lambda *args, **kwargs: {},
            set_binary_enabled_fn=lambda *args, **kwargs: {},
            backup_binary_fn=lambda *args, **kwargs: {},
            restore_binary_fn=lambda *args, **kwargs: {},
            binary_doctor_fn=forbidden_doctor,
            inventory_rows_fn=lambda **kwargs: [],
            completion_inventory_fn=lambda **kwargs: [],
        )


def test_doctor_exit_helpers_fail_only_when_defects_exist():
    assert doctor_rows_exit_code([{"name": "ok", "problems": []}]) == 0
    assert (
        doctor_rows_exit_code([{"name": "bad", "problems": ["missing target"]}])
        == DOCTOR_FAILURE_EXIT
    )
    assert doctor_issues_exit_code([]) == 0
    assert doctor_issues_exit_code(["missing zsh hook"]) == DOCTOR_FAILURE_EXIT


def test_dotcli_top_level_version_uses_single_source():
    result = run_dotcli("--version")

    assert result.returncode == 0
    assert result.stdout.strip() == f"dotcli {get_version()}"


def test_dotcli_web_parser_supports_version(capsys):
    with pytest.raises(SystemExit) as excinfo:
        web_server.main(["--version"])

    assert excinfo.value.code == 0
    assert capsys.readouterr().out.strip() == f"dotcli-web {get_version()}"


def test_dotcli_web_entrypoint_uses_typed_error_boundary(capsys):
    result = web_server.main(["--host", "0.0.0.0"])

    captured = capsys.readouterr()
    assert result == 2
    assert "localhost only" in captured.err
    assert "Traceback" not in captured.out + captured.err


def test_noninteractive_mode_disables_prompts_and_editors(monkeypatch, tmp_path):
    monkeypatch.setenv("DOTCLI_NONINTERACTIVE", "1")
    monkeypatch.setattr("builtins.input", lambda prompt="": pytest.fail("prompted"))

    assert (
        pick_or_prompt_name(
            None,
            prompt_label="binary",
            options=["one"],
            input_prompt="Enter binary name: ",
        )
        is None
    )
    with pytest.raises(ValueError, match="noninteractive"):
        open_in_editor(tmp_path / "entry.txt")
