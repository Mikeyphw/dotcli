from argparse import Namespace
import subprocess
from unittest.mock import call, patch

import pytest

from dotcli import git


@patch("dotcli.git.Console")
@patch("dotcli.git.subprocess.run")
def test_git_push_dry_run_with_auto_add(mock_run, mock_console):
    assert git.git_push(dry_run=True, verbose=False, auto_add=True) is True
    mock_run.assert_not_called()
    assert mock_console.return_value.print.call_count == 2


@patch("dotcli.git.Console")
@patch("dotcli.git.subprocess.run")
def test_git_push_runs_add_then_push(mock_run, mock_console):
    assert git.git_push(dry_run=False, verbose=False, auto_add=True) is True
    assert mock_run.call_args_list == [
        call(["git", "add", "."], cwd=git.DOTCLI_DIR, check=True, capture_output=True),
        call(["git", "push"], cwd=git.DOTCLI_DIR, check=True, capture_output=True),
    ]
    assert mock_console.return_value.print.called


@patch("dotcli.git.Console")
@patch(
    "dotcli.git.subprocess.run",
    side_effect=subprocess.CalledProcessError(1, ["git", "push"], stderr="Updates were rejected"),
)
def test_git_push_reports_conflict_hint(mock_run, mock_console):
    assert git.git_push(dry_run=False, verbose=False, auto_add=False) is False
    printed = " ".join(str(args[0]) for args, _ in mock_console.return_value.print.call_args_list)
    assert "pull first" in printed


@patch("dotcli.git.Console")
@patch("dotcli.git.subprocess.run")
def test_git_pull_runs_command(mock_run, mock_console):
    assert git.git_pull(dry_run=False, verbose=True) is True
    mock_run.assert_called_once_with(
        ["git", "pull", "--verbose"],
        cwd=git.DOTCLI_DIR,
        check=True,
        capture_output=False,
    )
    assert mock_console.return_value.print.called


@patch("dotcli.git.Console")
@patch("dotcli.git.subprocess.run")
def test_resolve_conflicts_dry_run_lists_conflicted_files(mock_run, mock_console):
    mock_run.return_value.stdout = "UU a.py\n M b.py\nUU c.py\n"
    assert git.resolve_conflicts(dry_run=True, verbose=False) is True
    mock_run.assert_called_once_with(
        ["git", "status", "--porcelain"],
        cwd=git.DOTCLI_DIR,
        capture_output=True,
        text=True,
        check=True,
    )
    printed = " ".join(str(args[0]) for args, _ in mock_console.return_value.print.call_args_list)
    assert "a.py, c.py" in printed


@patch("dotcli.git.rsync_exec")
@patch("dotcli.git.is_chroot_host", side_effect=lambda host: host == "chroot")
@patch("dotcli.git.get_hosts", return_value=["current", "remote1", "chroot"])
@patch("dotcli.git.get_host", return_value="current")
@patch("dotcli.git.git_push", return_value=True)
def test_git_push_main_propagates_to_other_hosts(mock_push, mock_get_host, mock_get_hosts, mock_is_chroot, mock_rsync_exec):
    git.git_push_main(Namespace(dry_run=False, verbose=False, auto_add=False, all=True))
    mock_rsync_exec.assert_called_once_with("remote1", "dotcli git pull", dry_run=False, verbose=False)


@patch("dotcli.git.git_pull", return_value=False)
def test_git_pull_main_exits_on_failure(mock_pull):
    with pytest.raises(SystemExit):
        git.git_pull_main(Namespace(dry_run=False, verbose=False, all=False))
