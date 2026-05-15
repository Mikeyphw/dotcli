
from unittest.mock import patch, MagicMock
import urllib.error

from dotcli import rsync


@patch("dotcli.rsync.time.sleep")
@patch("dotcli.rsync.subprocess.run")
@patch("dotcli.rsync.urllib.request.urlopen")
@patch("dotcli.rsync.get_host_metadata")
def test_termux_trigger_posts_wake_request_and_waits_for_ssh(mock_metadata, mock_urlopen, mock_run, mock_sleep):
    mock_metadata.return_value = {"ip": "192.0.2.10", "wake_port": 8080, "user": "u", "port": 8022}
    mock_response = MagicMock()
    mock_response.read.return_value = b"ok"
    mock_urlopen.return_value.__enter__.return_value = mock_response

    assert rsync.termux_trigger("termux", verbose=True) is True

    request = mock_urlopen.call_args.args[0]
    assert request.full_url == "http://192.0.2.10:8080"
    assert request.data == b"wake-ssh"
    assert request.get_method() == "POST"
    mock_run.assert_called_once_with(
        ["ssh", "-o", "ConnectTimeout=2", "-o", "BatchMode=yes", "-p", "8022", "u@192.0.2.10", "date"],
        capture_output=True,
        check=True,
        timeout=5,
    )


@patch("dotcli.rsync.urllib.request.urlopen", side_effect=urllib.error.URLError("boom"))
@patch("dotcli.rsync.get_host_metadata", return_value={"ip": "192.0.2.10", "wake_port": 8080})
def test_termux_trigger_returns_false_when_post_fails(mock_metadata, mock_urlopen):
    assert rsync.termux_trigger("termux", verbose=True) is False
