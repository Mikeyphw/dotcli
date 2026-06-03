from __future__ import annotations

import builtins
import subprocess

import pytest

from dotcli.errors import ExternalServiceError, NotFoundError, PermissionError, ValidationError
from dotcli.services import shell_assets


def test_manifest_path_rejects_unknown_kind():
    with pytest.raises(ValidationError):
        shell_assets.manifest_path_for_kind("secret")


def test_render_shell_assets_requires_host_and_context():
    with pytest.raises(ValidationError):
        shell_assets.render_shell_assets("", "login")
    with pytest.raises(ValidationError):
        shell_assets.render_shell_assets("workstation", "")


def test_show_shell_asset_delegates(monkeypatch):
    monkeypatch.setattr(shell_assets.legacy_shell_assets, "show_shell_asset", lambda kind, key: {"kind": kind, "key": key})
    assert shell_assets.show_shell_asset("alias", "ll") == {"kind": "alias", "key": "ll"}


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (FileNotFoundError("missing"), NotFoundError),
        (builtins.PermissionError("denied"), PermissionError),
        (subprocess.CalledProcessError(1, ["cmd"]), ExternalServiceError),
        (ValueError("bad"), ValidationError),
    ],
)
def test_error_mapping(monkeypatch, exc, expected):
    def boom(kind, key):
        raise exc

    monkeypatch.setattr(shell_assets.legacy_shell_assets, "show_shell_asset", boom)
    with pytest.raises(expected):
        shell_assets.show_shell_asset("alias", "ll")
