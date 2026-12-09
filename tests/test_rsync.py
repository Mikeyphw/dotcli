import http.client
import subprocess
import urllib.error
from unittest.mock import MagicMock, patch

from dotcli import rsync


def test_termux_root_is_termux_related_host():
    assert rsync.is_termux_related_host({"kind": "termux"}) is True
    assert rsync.is_termux_related_host("termux_root") is True


@patch("dotcli.rsync.time.sleep")
@patch("dotcli.rsync.run_cancellable")
@patch("dotcli.rsync.urllib.request.urlopen")
@patch("dotcli.rsync.get_host_metadata")
def test_termux_trigger_posts_wake_request_and_waits_for_ssh(
    mock_metadata, mock_urlopen, mock_run, mock_sleep
):
    mock_metadata.return_value = {
        "ip": "192.0.2.10",
        "wake_port": 8080,
        "user": "u",
        "port": 8022,
    }
    mock_response = MagicMock()
    mock_response.read.return_value = b"ok"
    mock_urlopen.return_value.__enter__.return_value = mock_response

    assert rsync.termux_trigger("termux", verbose=True) is True

    request = mock_urlopen.call_args.args[0]
    assert request.full_url == "http://192.0.2.10:8080"
    assert request.data == b"wake-ssh"
    assert request.get_method() == "POST"
    mock_run.assert_called_once_with(
        [
            "ssh",
            "-o",
            "ConnectTimeout=8",
            "-o",
            "ConnectionAttempts=1",
            "-o",
            "BatchMode=yes",
            "-p",
            "8022",
            "u@192.0.2.10",
            "date",
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=12,
        mutating=False,
        step=None,
        interactive=False,
    )


@patch("dotcli.rsync.urllib.request.urlopen", side_effect=urllib.error.URLError("boom"))
@patch(
    "dotcli.rsync.get_host_metadata",
    return_value={"ip": "192.0.2.10", "wake_port": 8080},
)
def test_termux_trigger_returns_false_when_post_fails(mock_metadata, mock_urlopen):
    assert rsync.termux_trigger("termux", verbose=True) is False


@patch(
    "dotcli.rsync.urllib.request.urlopen",
    side_effect=http.client.BadStatusLine("SSH-2.0-OpenSSH_10.3"),
)
@patch(
    "dotcli.rsync.get_host_metadata",
    return_value={"ip": "192.0.2.10", "wake_port": 8022},
)
def test_termux_trigger_returns_false_when_post_hits_ssh_port(
    mock_metadata, mock_urlopen
):
    assert rsync.termux_trigger("termux", verbose=True) is False


@patch("dotcli.rsync.termux_trigger", return_value=True)
@patch("dotcli.rsync.run_cancellable")
@patch("dotcli.rsync._load_hosts_config")
def test_rsync_exec_wakes_named_termux_host_after_ssh_failure(
    mock_hosts, mock_run, mock_trigger
):
    mock_hosts.return_value = {
        "termux": {
            "enabled": True,
            "user": "u",
            "ip": "192.0.2.10",
            "port": 8022,
            "home": "/data/data/com.termux/files/home",
        }
    }
    mock_run.side_effect = [
        subprocess.CalledProcessError(255, ["ssh"]),
        MagicMock(returncode=0),
    ]

    assert rsync.rsync_exec("termux", "dotcli git pull", verbose=False) is True

    expected_cmd = [
        "ssh",
        "-o",
        "ConnectTimeout=8",
        "-o",
        "ConnectionAttempts=1",
        "-o",
        "BatchMode=yes",
        "-p",
        "8022",
        "u@192.0.2.10",
        "dotcli git pull",
    ]
    assert mock_run.call_count == 2
    assert mock_run.call_args_list[0].args[0] == expected_cmd
    assert mock_run.call_args_list[1].args[0] == expected_cmd
    mock_trigger.assert_called_once_with("termux", False)


@patch("dotcli.rsync.termux_trigger", return_value=True)
@patch("dotcli.rsync.run_cancellable")
@patch("dotcli.rsync._load_hosts_config")
def test_rsync_exec_wakes_named_termux_root_host_after_ssh_failure(
    mock_hosts, mock_run, mock_trigger
):
    mock_hosts.return_value = {
        "termux_root": {
            "enabled": True,
            "kind": "termux",
            "user": "root",
            "ip": "192.0.2.10",
            "port": 8022,
            "home": "/data/data/com.termux/files/home",
        }
    }
    mock_run.side_effect = [
        subprocess.CalledProcessError(255, ["ssh"]),
        MagicMock(returncode=0),
    ]

    assert rsync.rsync_exec("termux_root", "dotcli git pull", verbose=False) is True

    expected_cmd = [
        "ssh",
        "-o",
        "ConnectTimeout=8",
        "-o",
        "ConnectionAttempts=1",
        "-o",
        "BatchMode=yes",
        "-p",
        "8022",
        "root@192.0.2.10",
        "dotcli git pull",
    ]
    assert mock_run.call_count == 2
    assert mock_run.call_args_list[0].args[0] == expected_cmd
    assert mock_run.call_args_list[1].args[0] == expected_cmd
    mock_trigger.assert_called_once_with("termux_root", False)


@patch("dotcli.rsync.time.sleep")
@patch("dotcli.rsync._send_command_paths")
@patch("dotcli.rsync.run_cancellable")
@patch("dotcli.rsync.get_host_metadata")
def test_named_termux_trigger_uses_send_command_without_wake_port(
    mock_metadata, mock_run, mock_paths, mock_sleep, tmp_path
):
    helper = tmp_path / "send_command"
    helper.write_text("#!/bin/sh\n", encoding="utf-8")
    mock_paths.return_value = [helper]
    mock_metadata.return_value = {"ip": "192.0.2.10", "user": "u", "port": 8022}
    mock_run.side_effect = [
        MagicMock(stdout="remote ok\n", stderr="", returncode=0),
        MagicMock(stdout="", stderr="", returncode=0),
    ]

    assert rsync.termux_trigger("termux", verbose=True) is True

    assert mock_run.call_args_list[0].args[0] == [
        str(helper),
        "--ip",
        "192.0.2.10",
        "--timeout",
        "30",
        "termux-wake-lock && sshd && exit 0",
    ]
    assert mock_run.call_args_list[1].args[0] == [
        "ssh",
        "-o",
        "ConnectTimeout=8",
        "-o",
        "ConnectionAttempts=1",
        "-o",
        "BatchMode=yes",
        "-p",
        "8022",
        "u@192.0.2.10",
        "date",
    ]


@patch("dotcli.rsync.termux_trigger")
@patch(
    "dotcli.rsync.run_cancellable",
    side_effect=subprocess.CalledProcessError(127, ["ssh"]),
)
@patch("dotcli.rsync._load_hosts_config")
def test_rsync_exec_does_not_wake_when_remote_command_is_missing(
    mock_hosts, mock_run, mock_trigger
):
    mock_hosts.return_value = {
        "termux": {
            "enabled": True,
            "user": "u",
            "ip": "192.0.2.10",
            "port": 8022,
            "home": "/data/data/com.termux/files/home",
        }
    }

    assert rsync.rsync_exec("termux", "dotcli git pull", verbose=False) is False

    mock_trigger.assert_not_called()


@patch("dotcli.rsync.run_cancellable")
@patch("dotcli.rsync._load_hosts_config")
def test_rsync_sync_uses_receiver_ownership_for_named_termux_host(mock_hosts, mock_run):
    mock_hosts.return_value = {
        "termux": {
            "enabled": True,
            "user": "u",
            "ip": "192.0.2.10",
            "port": 8022,
            "home": "/data/data/com.termux/files/home",
        }
    }

    assert rsync.rsync_sync("termux", dry_run=True, verbose=False) is True

    cmd = mock_run.call_args.args[0]
    assert "--no-owner" in cmd
    assert "--no-group" in cmd
