from __future__ import annotations

import builtins
import subprocess

import pytest

from dotcli.errors import ExternalServiceError, NotFoundError, PermissionError, ValidationError
from dotcli.services import git


def test_git_push_delegates(monkeypatch):
    monkeypatch.setattr(git.legacy_git, "git_push", lambda **kwargs: kwargs)
    assert git.git_push(dry_run=True, verbose=True, auto_add=True) == {
        "dry_run": True,
        "verbose": True,
        "auto_add": True,
    }


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (FileNotFoundError("missing"), NotFoundError),
        (builtins.PermissionError("denied"), PermissionError),
        (subprocess.CalledProcessError(1, ["git"]), ExternalServiceError),
        (ValueError("bad"), ValidationError),
    ],
)
def test_error_mapping(monkeypatch, exc, expected):
    def boom(**kwargs):
        raise exc

    monkeypatch.setattr(git.legacy_git, "git_status", boom)
    with pytest.raises(expected):
        git.git_status()
