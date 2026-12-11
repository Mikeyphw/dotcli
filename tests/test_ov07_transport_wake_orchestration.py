from __future__ import annotations

import subprocess
from argparse import Namespace
from unittest.mock import MagicMock

import yaml

from dotcli import git, rsync


def test_send_command_wake_uses_configured_ip_timeout_and_returncode(
    monkeypatch, tmp_path
):
    helper = tmp_path / "send_command"
    helper.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setattr(rsync, "_send_command_paths", lambda: [helper])
    monkeypatch.setattr(
        rsync,
        "get_host_metadata",
        lambda host: {"kind": "termux", "ip": "192.0.2.44", "user": "u", "port": 8022},
    )
    monkeypatch.setattr(rsync.time, "sleep", lambda _seconds: None)
    calls: list[list[str]] = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        if cmd[0] == str(helper):
            return MagicMock(
                stdout="remote stdout\n", stderr="remote stderr\n", returncode=0
            )
        return MagicMock(stdout="", stderr="", returncode=0)

    monkeypatch.setattr(rsync, "run_cancellable", fake_run)

    assert rsync.termux_trigger("phone", verbose=True) is True
    assert calls[0] == [
        str(helper),
        "--ip",
        "192.0.2.44",
        "--timeout",
        "30",
        "termux-wake-lock && sshd && exit 0",
    ]
    assert calls[1][:7] == [
        "ssh",
        "-o",
        "ConnectTimeout=8",
        "-o",
        "ConnectionAttempts=1",
        "-o",
        "BatchMode=yes",
    ]


def test_ssh_probe_and_exec_share_noninteractive_timeout_policy():
    metadata = {"user": "u", "ip": "192.0.2.10", "port": 8022}
    probe = rsync._ssh_test_cmd(metadata)
    exec_cmd = rsync._ssh_command_for(metadata, "echo ok")

    assert probe[:-1] == exec_cmd[:-1]
    assert "ConnectTimeout=8" in probe
    assert "ConnectionAttempts=1" in probe
    assert "BatchMode=yes" in probe


def test_non_connectivity_ssh_255_does_not_attempt_wake(monkeypatch):
    monkeypatch.setattr(
        rsync,
        "_load_hosts_config",
        lambda: {
            "phone": {
                "enabled": True,
                "kind": "termux",
                "user": "u",
                "ip": "192.0.2.10",
                "port": 8022,
                "home": "/data/data/com.termux/files/home",
            }
        },
    )
    wake_calls: list[str] = []
    monkeypatch.setattr(
        rsync,
        "termux_trigger",
        lambda host, verbose=False: wake_calls.append(host) or True,
    )

    def fake_run(cmd, **kwargs):
        raise subprocess.CalledProcessError(
            255, cmd, stderr="Permission denied (publickey)"
        )

    monkeypatch.setattr(rsync, "run_cancellable", fake_run)

    result = rsync.rsync_exec_result("phone", "echo ok")
    assert result.ok is False
    assert result.classification == "command"
    assert wake_calls == []


def test_rsync_sync_uses_configured_home_and_transport_options(monkeypatch):
    monkeypatch.setattr(
        rsync,
        "_load_hosts_config",
        lambda: {
            "workstation": {
                "enabled": True,
                "user": "alice",
                "ip": "192.0.2.50",
                "port": 2222,
                "home": "/srv/alice",
            }
        },
    )
    seen: list[list[str]] = []

    def fake_run(cmd, **kwargs):
        seen.append(cmd)
        return MagicMock(stdout="listing\n", stderr="", returncode=0)

    monkeypatch.setattr(rsync, "run_cancellable", fake_run)

    assert rsync.rsync_sync("workstation", dry_run=True, verbose=False) is True
    cmd = seen[0]
    assert (
        "ssh -o ConnectTimeout=8 -o ConnectionAttempts=1 -o BatchMode=yes -p 2222"
        in cmd
    )
    assert cmd[-1] == "alice@192.0.2.50:/srv/alice/.dotfiles"


def test_rsync_all_hosts_excludes_current_host(monkeypatch):
    monkeypatch.setattr(rsync, "get_host", lambda: "local")
    args = Namespace(all=True, host=None)

    assert rsync._requested_rsync_hosts(args, ["local", "alpha", "beta"]) == [
        "alpha",
        "beta",
    ]


def test_checked_in_newhost_is_disabled_fixture():
    with open("dotfiles/bin/hosts.yaml", encoding="utf-8") as stream:
        hosts = yaml.safe_load(stream)
    assert hosts["newhost"]["enabled"] is False


def test_rsync_exec_result_preserves_remote_stdout_stderr(monkeypatch):
    monkeypatch.setattr(
        rsync,
        "_load_hosts_config",
        lambda: {
            "alpha": {
                "enabled": True,
                "user": "u",
                "ip": "192.0.2.10",
                "port": 22,
                "home": "/home/u",
            }
        },
    )
    monkeypatch.setattr(
        rsync,
        "run_cancellable",
        lambda cmd, **kwargs: MagicMock(
            stdout="remote out\n", stderr="remote err\n", returncode=0
        ),
    )

    result = rsync.rsync_exec_result("alpha", "printf ok")

    assert result.ok is True
    assert result.stdout == "remote out\n"
    assert result.stderr == "remote err\n"
    assert "remote out" in result.diagnostics
    assert "remote err" in result.diagnostics


def test_git_propagation_uses_remote_home_metadata(monkeypatch):
    monkeypatch.setattr(
        git, "get_host_metadata", lambda host: {"home": "/opt/dot user"}
    )

    command = git._remote_dotcli_command_for_host("alpha", "git", "pull")

    assert command.startswith("zsh -lc ")
    assert "/opt/dot user/.local/bin/dotcli" in command
    assert "git pull" in command


def test_conflict_resolution_matrix_handles_modify_delete_and_rebase_continue():
    conflicts = git._parse_conflicts("UU both.py\nUD deleted-by-them.py\nDD gone.py\n")

    assert conflicts == [
        git.ConflictEntry("UU", "both.py"),
        git.ConflictEntry("UD", "deleted-by-them.py"),
        git.ConflictEntry("DD", "gone.py"),
    ]
    assert git._resolution_commands(conflicts[0]) == [
        ["git", "checkout", "--theirs", "--", "both.py"],
        ["git", "add", "--", "both.py"],
    ]
    assert git._resolution_commands(conflicts[1]) == [
        ["git", "rm", "--ignore-unmatch", "--", "deleted-by-them.py"]
    ]
    assert git._resolution_commands(conflicts[2]) == [
        ["git", "rm", "--ignore-unmatch", "--", "gone.py"]
    ]
    assert git._continue_command_for_state("rebase") == [
        "git",
        "-c",
        "maintenance.auto=false",
        "-c",
        "gc.auto=0",
        "rebase",
        "--continue",
    ]
    assert git._continue_command_for_state("cherry-pick") == [
        "git",
        "-c",
        "maintenance.auto=false",
        "-c",
        "gc.auto=0",
        "cherry-pick",
        "--continue",
    ]
    assert git._continue_command_for_state("revert") == [
        "git",
        "-c",
        "maintenance.auto=false",
        "-c",
        "gc.auto=0",
        "revert",
        "--continue",
    ]


def test_git_resolve_conflicts_runs_state_aware_commands(monkeypatch, tmp_path):
    repo = tmp_path / "repo"
    (repo / "dotfiles").mkdir(parents=True)
    (repo / ".git" / "rebase-merge").mkdir(parents=True)
    monkeypatch.setenv("DOTCLI_REPO_ROOT", str(repo))
    calls: list[list[str]] = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        if cmd == ["git", "--no-optional-locks", "status", "--porcelain"]:
            return MagicMock(
                stdout="UD removed.txt\nUU kept.txt\n", stderr="", returncode=0
            )
        return MagicMock(stdout="", stderr="", returncode=0)

    monkeypatch.setattr(git, "run_cancellable", fake_run)

    assert git.resolve_conflicts(dry_run=False, verbose=False) is True
    assert calls == [
        ["git", "--no-optional-locks", "status", "--porcelain"],
        ["git", "rm", "--ignore-unmatch", "--", "removed.txt"],
        ["git", "checkout", "--theirs", "--", "kept.txt"],
        ["git", "add", "--", "kept.txt"],
        [
            "git",
            "-c",
            "maintenance.auto=false",
            "-c",
            "gc.auto=0",
            "rebase",
            "--continue",
        ],
    ]
