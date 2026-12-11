import subprocess
from argparse import Namespace
from unittest.mock import MagicMock, call, patch

import pytest

from dotcli import git


@patch("dotcli.git.Console")
@patch("dotcli.git.run_cancellable")
def test_git_push_dry_run_prints_publish_commands(mock_run, mock_console):
    assert git.git_push(dry_run=True, verbose=False, auto_add=True) is True
    mock_run.assert_not_called()
    printed = [
        str(args[0]) for args, _ in mock_console.return_value.print.call_args_list
    ]
    assert any("git add -A" in line for line in printed)
    assert any(
        "git -c maintenance.auto=false -c gc.auto=0 commit -m dotcli update" in line
        for line in printed
    )
    assert any(
        "git -c maintenance.auto=false -c gc.auto=0 push" in line for line in printed
    )


@patch("dotcli.git.Console")
@patch("dotcli.git.run_cancellable")
def test_git_push_runs_add_commit_then_push(mock_run, mock_console, reviewed_git_route):
    mock_run.side_effect = [
        MagicMock(returncode=0),
        MagicMock(returncode=1),
        MagicMock(returncode=0),
        MagicMock(returncode=0),
    ]
    assert git.git_push(dry_run=False, verbose=False, auto_add=True) is True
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
                "commit",
                "-m",
                "dotcli update",
            ],
            step="git commit",
            cwd=git.DOTCLI_DIR,
            check=True,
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
                "2" * 40 + ":refs/heads/main",
            ],
            step="git push",
            cwd=git.DOTCLI_DIR,
            check=True,
            capture_output=True,
        ),
    ]
    assert mock_console.return_value.print.called


@patch("dotcli.git.Console")
@patch("dotcli.git.run_cancellable")
def test_git_push_uses_custom_commit_message(
    mock_run, mock_console, reviewed_git_route
):
    mock_run.side_effect = [
        MagicMock(returncode=0),
        MagicMock(returncode=1),
        MagicMock(returncode=0),
        MagicMock(returncode=0),
    ]
    assert (
        git.git_push(dry_run=False, verbose=False, auto_add=True, message="ship it")
        is True
    )
    assert mock_run.call_args_list[2] == call(
        [
            "git",
            "-c",
            "maintenance.auto=false",
            "-c",
            "gc.auto=0",
            "commit",
            "-m",
            "ship it",
        ],
        step="git commit",
        cwd=git.DOTCLI_DIR,
        check=True,
        capture_output=True,
    )


@patch("dotcli.git.Console")
@patch(
    "dotcli.git.run_cancellable",
    side_effect=[
        MagicMock(returncode=1),
        MagicMock(returncode=0),
        subprocess.CalledProcessError(
            1,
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
            stderr="Updates were rejected",
        ),
    ],
)
def test_git_push_reports_conflict_hint(mock_run, mock_console, reviewed_git_route):
    assert git.git_push(dry_run=False, verbose=False, auto_add=False) is False
    printed = " ".join(
        str(args[0]) for args, _ in mock_console.return_value.print.call_args_list
    )
    assert "pull first" in printed


@patch("dotcli.git.Console")
@patch("dotcli.git.run_cancellable")
def test_git_pull_runs_command(mock_run, mock_console, reviewed_git_route):
    assert git.git_pull(dry_run=False, verbose=True) is True
    mock_run.assert_called_once_with(
        [
            "git",
            "-c",
            "maintenance.auto=false",
            "-c",
            "gc.auto=0",
            "pull",
            "--ff-only",
            "--no-rebase",
            "--no-autostash",
            "--no-recurse-submodules",
            "--no-tags",
            "--no-prune",
            "--no-squash",
            "--verbose",
            "--",
            "origin",
            "refs/heads/main",
        ],
        step="git pull",
        cwd=git.DOTCLI_DIR,
        check=True,
        capture_output=False,
    )
    assert mock_console.return_value.print.called


@patch("dotcli.git.Console")
@patch("dotcli.git.run_cancellable")
def test_resolve_conflicts_dry_run_lists_conflicted_files(
    mock_run, mock_console, monkeypatch
):
    monkeypatch.setattr(git, "_git_state", lambda repo: "merge")
    monkeypatch.setattr(git, "_review_conflict_index", lambda repo, entries: {})
    mock_run.return_value.stdout = b"UU a.py\0 M b.py\0UU c.py\0"
    assert git.resolve_conflicts(dry_run=True, verbose=False) is True
    mock_run.assert_called_once_with(
        [
            "git",
            "--no-optional-locks",
            "status",
            "--porcelain=v1",
            "-z",
            "--untracked-files=no",
        ],
        mutating=False,
        cwd=git.DOTCLI_DIR,
        capture_output=True,
        check=True,
    )
    printed = " ".join(
        str(args[0]) for args, _ in mock_console.return_value.print.call_args_list
    )
    assert "UU 'a.py'" in printed and "UU 'c.py'" in printed


@patch(
    "dotcli.rsync._load_hosts_config", return_value={"remote1": {"ssh_host": "remote1"}}
)
@patch("dotcli.git.rsync_exec")
@patch("dotcli.git.is_chroot_host", side_effect=lambda host: host == "chroot")
@patch("dotcli.git.get_hosts", return_value=["current", "remote1", "chroot"])
@patch("dotcli.git.get_host", return_value="current")
@patch("dotcli.git.git_push", return_value=True)
def test_git_push_main_propagates_to_other_hosts(
    mock_push,
    mock_get_host,
    mock_get_hosts,
    mock_is_chroot,
    mock_rsync_exec,
    mock_routes,
):
    git.git_push_main(
        Namespace(
            dry_run=False,
            verbose=False,
            auto_add=False,
            all=True,
            hosts=[],
            message="dotcli update",
        )
    )
    mock_rsync_exec.assert_called_once_with(
        "remote1",
        "zsh -lc '~/.local/bin/dotcli git pull'",
        dry_run=False,
        verbose=False,
    )


@patch("dotcli.git.rsync_exec", side_effect=[False, True])
@patch(
    "dotcli.rsync._load_hosts_config",
    return_value={
        "current": {"enabled": True},
        "termux": {
            "enabled": True,
            "ssh_host": "termux",
            "home": "/data/data/com.termux/files/home",
        },
        "newhost": {"enabled": True, "ssh_host": "newhost", "home": "/home/alice"},
    },
)
@patch("dotcli.git.git_push", return_value=True)
def test_git_push_main_explicit_hosts_continue_after_remote_failure(
    mock_push, mock_hosts_config, mock_rsync_exec
):
    result = git.git_push_main(
        Namespace(
            dry_run=False,
            verbose=False,
            auto_add=False,
            all=False,
            hosts=["termux", "newhost"],
            message="sync",
        )
    )
    assert result.ok is False
    assert result.failures == ("termux",)
    assert mock_rsync_exec.call_args_list == [
        call(
            "termux",
            "zsh -lc '/data/data/com.termux/files/home/.local/bin/dotcli git pull'",
            dry_run=False,
            verbose=False,
        ),
        call(
            "newhost",
            "zsh -lc '/home/alice/.local/bin/dotcli git pull'",
            dry_run=False,
            verbose=False,
        ),
    ]


@patch("dotcli.git.git_push")
@patch("dotcli.git.get_hosts", return_value=["current", "termux"])
def test_git_push_main_rejects_unknown_explicit_host_before_local_push(
    mock_get_hosts, mock_push
):
    from dotcli.errors import ValidationError

    with pytest.raises(ValidationError):
        git.git_push_main(
            Namespace(
                dry_run=False,
                verbose=False,
                auto_add=False,
                all=False,
                hosts=["missing"],
                message="sync",
            )
        )
    mock_push.assert_not_called()


@patch("dotcli.git.rsync_exec")
@patch("dotcli.git.git_push")
@patch(
    "dotcli.rsync._load_hosts_config",
    return_value={"newhost": {"enabled": False, "home": "/home/alice"}},
)
def test_git_propagation_refuses_disabled_host_before_any_mutation(
    mock_hosts_config, mock_push, mock_rsync_exec
):
    from dotcli.errors import ValidationError

    args = Namespace(
        dry_run=False,
        verbose=False,
        auto_add=False,
        all=False,
        hosts=["newhost"],
        message="sync",
    )
    with pytest.raises(ValidationError, match="Unknown or disabled"):
        git.git_push_main(args)
    # A stale selection cannot override the subsequent metadata check either.
    with (
        patch("dotcli.git.get_hosts", return_value=["newhost"]),
        pytest.raises(ValidationError, match="Host newhost not found or disabled"),
    ):
        git.git_push_main(args)
    mock_push.assert_not_called()
    mock_rsync_exec.assert_not_called()


@patch("dotcli.git.git_pull", return_value=False)
def test_git_pull_main_returns_failed_result(mock_pull):
    result = git.git_pull_main(Namespace(dry_run=False, verbose=False, all=False))
    assert result.ok is False
    assert result.failures == ("local",)
