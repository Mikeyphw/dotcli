from __future__ import annotations

import json
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from dotcli import git
from dotcli.cli.parser import build_parser
from dotcli.errors import NotFoundError
from dotcli.services.host_lifecycle import apply_host_remove, plan_host_remove


def _run(cmd: list[str], cwd: Path) -> None:
    subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True)


def _init_repo(tmp_path: Path) -> tuple[Path, Path]:
    repo = tmp_path / "repo"
    remote = tmp_path / "remote.git"
    repo.mkdir()
    (repo / "dotfiles").mkdir()
    _run(["git", "init", "-b", "main"], repo)
    _run(["git", "config", "user.email", "dotcli@example.test"], repo)
    _run(["git", "config", "user.name", "Dotcli Tests"], repo)
    (repo / "tracked.txt").write_text("initial\n", encoding="utf-8")
    _run(["git", "add", "tracked.txt"], repo)
    _run(["git", "commit", "-m", "initial"], repo)
    _run(["git", "init", "--bare", "-b", "main", str(remote)], tmp_path)
    _run(["git", "remote", "add", "origin", str(remote)], repo)
    _run(["git", "push", "-u", "origin", "main"], repo)
    return repo, remote


def test_git_push_auto_add_false_leaves_unstaged_and_untracked_files_untouched(
    tmp_path, monkeypatch
):
    repo, _remote = _init_repo(tmp_path)
    monkeypatch.setenv("DOTCLI_REPO_ROOT", str(repo))

    (repo / "staged.txt").write_text("staged\n", encoding="utf-8")
    _run(["git", "add", "staged.txt"], repo)
    (repo / "tracked.txt").write_text("local unstaged edit\n", encoding="utf-8")
    (repo / "untracked.txt").write_text("must not be staged\n", encoding="utf-8")

    trace = tmp_path / "supervised-git-trace.jsonl"
    monkeypatch.setenv("GIT_TRACE2_EVENT", str(trace))
    assert git.git_push(auto_add=False, message="commit staged only") is True
    events = [json.loads(line) for line in trace.read_text().splitlines()]
    clients = [
        event
        for event in events
        if event.get("event") == "start"
        and event.get("argv", [])[:5]
        == ["git", "-c", "maintenance.auto=false", "-c", "gc.auto=0"]
    ]
    assert {event["argv"][5] for event in clients} == {"commit", "push"}
    client_sessions = {event["sid"] for event in clients}
    # The receiving repository has independent maintenance policy, even
    # when a local file transport is used. Only the clients are controlled.
    assert not any(
        event.get("event") == "child_start"
        and event.get("sid") in client_sessions
        and "maintenance" in event.get("argv", [])
        and "--auto" in event.get("argv", [])
        for event in events
    ), "supervised Git clients must not spawn implicit maintenance"

    status = subprocess.run(
        ["git", "--no-optional-locks", "status", "--porcelain"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    assert " M tracked.txt" in status
    assert "?? untracked.txt" in status
    tree = subprocess.run(
        ["git", "ls-tree", "-r", "--name-only", "HEAD"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    assert "staged.txt" in tree
    assert "untracked.txt" not in tree


@patch("dotcli.git.Console")
@patch("dotcli.git.run_cancellable")
def test_git_push_default_never_runs_git_add(
    mock_run, mock_console, reviewed_git_route
):
    mock_run.side_effect = [
        MagicMock(returncode=1),
        MagicMock(returncode=0),
        MagicMock(returncode=0),
    ]

    assert git.git_push(dry_run=False, verbose=False, auto_add=False) is True

    assert [args.args[0] for args in mock_run.call_args_list] == [
        ["git", "diff", "--cached", "--quiet", "--exit-code"],
        [
            "git",
            "-c",
            "maintenance.auto=false",
            "-c",
            "gc.auto=0",
            "commit",
            "-m",
            "dotcli update",
        ],
        [
            "git",
            "-c",
            "maintenance.auto=false",
            "-c",
            "gc.auto=0",
            "push",
            "--no-force",
            "--no-mirror",
            "--no-follow-tags",
            "--recurse-submodules=check",
            "--",
            "origin",
            "2" * 40 + ":refs/heads/main",
        ],
    ]


@patch("dotcli.git.Console")
@patch("dotcli.git.run_cancellable")
def test_git_status_dry_run_still_executes_status_and_prints_output(
    mock_run, mock_console, monkeypatch
):
    monkeypatch.setattr(git, "_verified_git_dir", lambda repo: repo / ".git")
    mock_run.return_value = MagicMock(stdout=" M tracked.txt\n?? new.txt\n")

    assert git.git_status(dry_run=True, verbose=False) is True

    mock_run.assert_called_once_with(
        ["git", "--no-optional-locks", "status", "--short"],
        mutating=False,
        cwd=git.DOTCLI_DIR,
        check=True,
        capture_output=True,
        text=True,
    )
    printed = "\n".join(
        str(args[0]) for args, _kwargs in mock_console.return_value.print.call_args_list
    )
    assert "Would run:" in printed
    assert "tracked.txt" in printed
    assert "new.txt" in printed


def test_host_remove_parser_accepts_dry_run_and_if_exists():
    args = build_parser().parser.parse_args(
        ["host", "remove", "ghost", "--dry-run", "--if-exists"]
    )
    assert args.command == "host"
    assert args.host_command == "remove"
    assert args.host == "ghost"
    assert args.dry_run is True
    assert args.if_exists is True


def test_host_remove_missing_fails_by_default(tmp_path):
    with pytest.raises(NotFoundError):
        plan_host_remove(
            host_name="ghost",
            hosts_data={},
            dotclirc_data={"common": {}, "hosts": {}},
            hosts_path=tmp_path / "hosts.yaml",
            config_path=tmp_path / "dotclirc.yaml",
            dotfiles_dir=tmp_path / "dotfiles",
        )


def test_host_remove_if_exists_missing_is_noop_and_does_not_write(tmp_path):
    hosts_path = tmp_path / "hosts.yaml"
    config_path = tmp_path / "dotclirc.yaml"
    plan = plan_host_remove(
        host_name="ghost",
        hosts_data={},
        dotclirc_data={"common": {}, "hosts": {}},
        hosts_path=hosts_path,
        config_path=config_path,
        dotfiles_dir=tmp_path / "dotfiles",
        if_exists=True,
    )

    assert plan.changed is False
    removed_path = apply_host_remove(plan)

    assert removed_path == config_path.with_suffix("") / "hosts" / "ghost.yaml"
    assert not hosts_path.exists()
    assert not config_path.exists()
    assert not config_path.with_suffix("").exists()


def test_host_remove_repairs_dotclirc_only_partial_state(tmp_path):
    plan = plan_host_remove(
        host_name="ghost",
        hosts_data={"other": {"user": "m", "ip": "1.2.3.4", "port": 22, "home": "/h"}},
        dotclirc_data={
            "common": {},
            "hosts": {"ghost": {"files": {}}, "other": {"files": {}}},
        },
        hosts_path=tmp_path / "hosts.yaml",
        config_path=tmp_path / "dotclirc.yaml",
        dotfiles_dir=tmp_path / "dotfiles",
    )

    assert plan.changed is True
    assert sorted(plan.updated_hosts) == ["other"]
    assert sorted(plan.updated_dotclirc["hosts"]) == ["other"]
