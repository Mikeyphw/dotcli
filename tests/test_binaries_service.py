from __future__ import annotations

import builtins
import subprocess
from pathlib import Path

import pytest

from dotcli.errors import ExternalServiceError, NotFoundError, PermissionError, ValidationError
from dotcli.services import binaries


def test_add_binary_requires_name():
    with pytest.raises(ValidationError):
        binaries.add_binary("")


def test_import_binary_requires_path():
    with pytest.raises(ValidationError):
        binaries.import_binary(None)


def test_add_binary_delegates(monkeypatch):
    calls = {}

    def fake(name, **kwargs):
        calls["name"] = name
        calls["kwargs"] = kwargs
        return {"ok": True}

    monkeypatch.setattr(binaries.legacy_bins, "add_binary", fake)
    assert binaries.add_binary("fd", scope="host", host="phone") == {"ok": True}
    assert calls["name"] == "fd"
    assert calls["kwargs"]["scope"] == "host"
    assert calls["kwargs"]["host"] == "phone"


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
    def boom(name):
        raise exc

    monkeypatch.setattr(binaries.legacy_bins, "show_binary", boom)
    with pytest.raises(expected):
        binaries.show_binary("fd")


def test_restore_binary_converts_backup_path(monkeypatch, tmp_path):
    calls = {}

    def fake(name, backup_path=None):
        calls["name"] = name
        calls["backup_path"] = backup_path
        return "ok"

    monkeypatch.setattr(binaries.legacy_bins, "restore_binary", fake)
    backup_path = tmp_path / "backup"
    assert binaries.restore_binary("fd", backup_path) == "ok"
    assert calls["backup_path"] == Path(backup_path)
