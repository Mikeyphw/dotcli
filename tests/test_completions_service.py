from __future__ import annotations

import builtins
import subprocess

import pytest

from dotcli.errors import (
    ExternalServiceError,
    NotFoundError,
    PermissionError,
    ValidationError,
)
from dotcli.services import completions


def test_add_completion_requires_name():
    with pytest.raises(ValidationError):
        completions.add_completion("", target_name="git")


def test_find_completion_requires_binary_name():
    with pytest.raises(ValidationError):
        completions.find_completion_for_binary("", target_name="git", scope="common")


def test_show_completion_delegates(monkeypatch):
    monkeypatch.setattr(
        completions.legacy_completions, "show_completion", lambda name: {"name": name}
    )
    assert completions.show_completion("git") == {"name": "git"}


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (FileNotFoundError("missing"), NotFoundError),
        (builtins.PermissionError("denied"), PermissionError),
        (subprocess.CalledProcessError(1, ["cmd"]), ExternalServiceError),
    ],
)
def test_error_mapping(monkeypatch, exc, expected):
    def boom(name):
        raise exc

    monkeypatch.setattr(completions.legacy_completions, "generate_completion", boom)
    with pytest.raises(expected):
        completions.generate_completion("git")
