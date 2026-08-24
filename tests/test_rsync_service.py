from __future__ import annotations

import builtins
import subprocess

import pytest

from dotcli.errors import ExternalServiceError, NotFoundError, PermissionError, ValidationError
from dotcli.services import rsync


def test_rsync_sync_requires_host():
    with pytest.raises(ValidationError):
        rsync.rsync_sync("")


def test_rsync_exec_requires_command():
    with pytest.raises(ValidationError):
        rsync.rsync_exec("host1", [])
    with pytest.raises(ValidationError):
        rsync.rsync_exec("host1", "")


def test_rsync_exec_delegates(monkeypatch):
    monkeypatch.setattr(rsync.legacy_rsync, "rsync_exec", lambda host, command, dry_run=False, verbose=False: (host, command, dry_run, verbose))
    assert rsync.rsync_exec("host1", ["uname"], dry_run=True, verbose=True) == (
        "host1",
        "uname",
        True,
        True,
    )


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (KeyError("missing"), ValidationError),
        (FileNotFoundError("missing"), NotFoundError),
        (builtins.PermissionError("denied"), PermissionError),
        (subprocess.CalledProcessError(1, ["cmd"]), ExternalServiceError),
    ],
)
def test_error_mapping(monkeypatch, exc, expected):
    def boom(host, dry_run=False, verbose=False):
        raise exc

    monkeypatch.setattr(rsync.legacy_rsync, "rsync_sync", boom)
    with pytest.raises(expected):
        rsync.rsync_sync("host1")
