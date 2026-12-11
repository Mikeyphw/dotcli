from __future__ import annotations

import shlex
import subprocess
from unittest.mock import MagicMock, call, patch

import pytest

from dotcli import git, rsync
from dotcli.errors import ValidationError
from dotcli.services import rsync as rsync_service


@patch("dotcli.git.Console")
@patch("dotcli.git.run_cancellable")
def test_clean_tree_still_pushes_existing_commits(
    mock_run, mock_console, reviewed_git_route
):
    mock_run.side_effect = [
        MagicMock(returncode=0),
        MagicMock(returncode=0),
        MagicMock(returncode=0),
    ]

    assert git.git_push(auto_add=True) is True
    assert mock_run.call_args_list == [
        call(
            ["git", "add", "-A"],
            step="git staging",
            cwd=git.DOTCLI_DIR,
            check=True,
            capture_output=True,
        ),
        call(
            ["git", "diff", "--cached", "--quiet", "--exit-code"],
            mutating=False,
            cwd=git.DOTCLI_DIR,
            check=False,
            capture_output=True,
        ),
        call(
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
                "1" * 40 + ":refs/heads/main",
            ],
            step="git push",
            cwd=git.DOTCLI_DIR,
            check=True,
            capture_output=True,
        ),
    ]


@patch("dotcli.git.Console")
@patch("dotcli.git.run_cancellable")
def test_git_push_stops_when_staged_diff_probe_fails(
    mock_run, mock_console, reviewed_git_route
):
    mock_run.side_effect = [
        MagicMock(returncode=0),
        MagicMock(returncode=2),
    ]

    assert git.git_push(auto_add=True) is False
    assert mock_run.call_count == 2


@pytest.mark.parametrize("status", ["DD", "AU", "UD", "UA", "DU", "AA", "UU"])
@patch("dotcli.git.Console")
def test_resolve_conflicts_recognizes_every_unmerged_porcelain_state(
    mock_console,
    status,
    monkeypatch,
):
    monkeypatch.setattr(git, "_git_state", lambda repo: "merge")
    monkeypatch.setattr(git, "_review_conflict_index", lambda repo, entries: {})
    status_result = MagicMock(
        stdout=f"{status} conflict.txt\0 M ordinary.txt\0".encode()
    )
    with patch("dotcli.git.run_cancellable", return_value=status_result) as mock_run:
        assert git.resolve_conflicts(dry_run=True) is True

    mock_run.assert_called_once()
    rendered = " ".join(
        str(args[0]) for args, _ in mock_console.return_value.print.call_args_list
    )
    assert "conflict.txt" in rendered
    assert "ordinary.txt" not in rendered


@pytest.mark.parametrize("status", [" M", "M ", "??", "A "])
@patch("dotcli.git.Console")
def test_resolve_conflicts_ignores_non_unmerged_states(
    mock_console, status, monkeypatch
):
    monkeypatch.setattr(git, "_git_state", lambda repo: "none")
    status_result = MagicMock(stdout=f"{status} ordinary.txt\0".encode())
    with patch("dotcli.git.run_cancellable", return_value=status_result):
        assert git.resolve_conflicts(dry_run=True) is True

    rendered = " ".join(
        str(args[0]) for args, _ in mock_console.return_value.print.call_args_list
    )
    assert "No merge conflicts found" in rendered


def test_ssh_host_and_explicit_port_are_used_for_execution_and_probe():
    metadata = {
        "ssh_host": "termux-alias",
        "port": 8022,
    }
    assert rsync._ssh_command_for(metadata, "id") == [
        "ssh",
        "-o",
        "ConnectTimeout=8",
        "-o",
        "ConnectionAttempts=1",
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "UpdateHostKeys=no",
        "-o",
        "ControlMaster=no",
        "-o",
        "ControlPath=none",
        "-o",
        "ClearAllForwardings=yes",
        "-o",
        "ForwardAgent=no",
        "-o",
        "ForwardX11=no",
        "-o",
        "PermitLocalCommand=no",
        "-o",
        "RequestTTY=no",
        "-o",
        "ServerAliveInterval=5",
        "-o",
        "ServerAliveCountMax=2",
        "-p",
        "8022",
        "termux-alias",
        "id",
    ]
    assert rsync._ssh_test_cmd(metadata) == [
        "ssh",
        "-o",
        "ConnectTimeout=8",
        "-o",
        "ConnectionAttempts=1",
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "UpdateHostKeys=no",
        "-o",
        "ControlMaster=no",
        "-o",
        "ControlPath=none",
        "-o",
        "ClearAllForwardings=yes",
        "-o",
        "ForwardAgent=no",
        "-o",
        "ForwardX11=no",
        "-o",
        "PermitLocalCommand=no",
        "-o",
        "RequestTTY=no",
        "-o",
        "ServerAliveInterval=5",
        "-o",
        "ServerAliveCountMax=2",
        "-p",
        "8022",
        "termux-alias",
        "date",
    ]


@patch("dotcli.rsync.run_cancellable")
@patch("dotcli.rsync._load_hosts_config")
def test_rsync_sync_honors_port_with_ssh_host(mock_hosts, mock_run):
    mock_hosts.return_value = {
        "remote": {
            "enabled": True,
            "ssh_host": "remote-alias",
            "port": 8022,
        }
    }

    assert rsync.rsync_sync("remote", dry_run=True) is True
    cmd = mock_run.call_args.args[0]
    transport = cmd[cmd.index("-e") + 1]
    assert (
        transport
        == "ssh -o ConnectTimeout=8 -o ConnectionAttempts=1 -o BatchMode=yes -o StrictHostKeyChecking=yes -o UpdateHostKeys=no -o ControlMaster=no -o ControlPath=none -o ClearAllForwardings=yes -o ForwardAgent=no -o ForwardX11=no -o PermitLocalCommand=no -o RequestTTY=no -o ServerAliveInterval=5 -o ServerAliveCountMax=2 -p 8022"
    )
    assert cmd[-1] == "remote-alias:.dotfiles"


@patch("dotcli.rsync.time.sleep")
@patch("dotcli.rsync.run_cancellable")
def test_wake_wait_retries_timeout_then_succeeds(mock_run, mock_sleep):
    mock_run.side_effect = [
        subprocess.TimeoutExpired(["ssh"], timeout=5),
        MagicMock(returncode=0),
    ]
    metadata = {"ssh_host": "remote", "port": 8022}

    assert rsync._wait_for_ssh("remote", metadata, False, "wake") is True
    assert mock_run.call_count == 2


@patch("dotcli.rsync.time.sleep")
@patch("dotcli.rsync.run_cancellable")
def test_wake_wait_exhausts_repeated_timeouts(mock_run, mock_sleep):
    mock_run.side_effect = subprocess.TimeoutExpired(["ssh"], timeout=5)
    metadata = {"ssh_host": "remote", "port": 8022}

    assert rsync._wait_for_ssh("remote", metadata, False, "wake") is False
    assert mock_run.call_count == 30


@patch("dotcli.rsync.time.sleep")
@patch("dotcli.rsync.run_cancellable")
def test_wake_wait_retries_command_error_then_succeeds(mock_run, mock_sleep):
    mock_run.side_effect = [
        subprocess.CalledProcessError(
            255,
            ["ssh"],
            stderr="ssh: connect to host remote port 8022: Connection refused",
        ),
        MagicMock(returncode=0),
    ]
    metadata = {"ssh_host": "remote", "port": 8022}

    assert rsync._wait_for_ssh("remote", metadata, False, "wake") is True
    assert mock_run.call_count == 2


def test_rsync_service_quotes_argv_before_legacy_executor(monkeypatch):
    seen = {}

    def fake_exec(host, command, dry_run=False, verbose=False):
        seen["call"] = (host, command, dry_run, verbose)
        return True

    monkeypatch.setattr(rsync_service.legacy_rsync, "rsync_exec", fake_exec)

    assert (
        rsync_service.rsync_exec(
            "remote",
            ["printf", "%s\n", "hello world", "it's quoted"],
            dry_run=True,
            verbose=True,
        )
        is True
    )
    argv = ["printf", "%s\n", "hello world", "it's quoted"]
    assert seen["call"] == (
        "remote",
        shlex.join(argv),
        True,
        True,
    )


@pytest.mark.parametrize("command", [["echo", ""], ["echo", 7]])
def test_rsync_service_rejects_invalid_argv_elements(command):
    with pytest.raises(ValidationError):
        rsync_service.rsync_exec("remote", command)


@patch("dotcli.rsync.run_cancellable")
@patch("dotcli.rsync._load_hosts_config")
def test_chroot_rsync_targets_configured_chroot_filesystem(mock_hosts, mock_run):
    mock_hosts.return_value = {
        "chroot": {
            "enabled": True,
            "kind": "chroot",
            "ssh_host": "android",
            "port": 8022,
            "chroot_path": "/data/local/tmp/chrootubuntu/home/mike",
        }
    }

    assert rsync.rsync_sync("chroot", dry_run=True) is True
    cmd = mock_run.call_args.args[0]
    assert cmd[-1] == ("android:/data/local/tmp/chrootubuntu/home/mike/.dotfiles")
    assert (
        cmd[cmd.index("-e") + 1]
        == "ssh -o ConnectTimeout=8 -o ConnectionAttempts=1 -o BatchMode=yes -o StrictHostKeyChecking=yes -o UpdateHostKeys=no -o ControlMaster=no -o ControlPath=none -o ClearAllForwardings=yes -o ForwardAgent=no -o ForwardX11=no -o PermitLocalCommand=no -o RequestTTY=no -o ServerAliveInterval=5 -o ServerAliveCountMax=2 -p 8022"
    )


@patch("dotcli.rsync.run_cancellable")
@patch("dotcli.rsync._load_hosts_config")
def test_stabilization_rsync_is_non_deleting_and_rejects_option_destination(
    mock_hosts, mock_run
):
    mock_hosts.return_value = {"remote": {"enabled": True, "ssh_host": "remote-alias"}}
    assert rsync.rsync_sync("remote", dry_run=True)
    cmd = mock_run.call_args.args[0]
    assert "--delete" not in cmd
    assert cmd[-3] == "--"
    mock_run.reset_mock()
    mock_hosts.return_value["remote"]["ssh_host"] = "-oProxyCommand=unexpected"
    with pytest.raises(ValidationError, match="Invalid SSH destination"):
        rsync.rsync_sync("remote", dry_run=True)
    mock_run.assert_not_called()
