from __future__ import annotations

import subprocess

import pytest

import builtins

from dotcli.errors import ExternalServiceError, NotFoundError, PermissionError as DotcliPermissionError, ValidationError
from dotcli.services import zsh as zsh_service


def test_render_zsh_requires_host() -> None:
    with pytest.raises(ValidationError, match="host is required"):
        zsh_service.render_zsh("", context="user")


def test_zsh_why_requires_item() -> None:
    with pytest.raises(ValidationError, match="item is required"):
        zsh_service.zsh_why("host1", "user", "")


def test_add_plugin_delegates_to_legacy(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: dict[str, object] = {}

    def fake_add_plugin(plugin_name: str, **kwargs):
        calls["plugin_name"] = plugin_name
        calls["kwargs"] = kwargs
        return {"plugin": plugin_name, "group": kwargs["group"]}

    monkeypatch.setattr(zsh_service.legacy_zsh, "add_plugin", fake_add_plugin)

    result = zsh_service.add_plugin(
        "zsh-users/zsh-autosuggestions",
        group="core",
        phase="init",
        host="host1",
        order=10,
        before="foo/bar",
        after=None,
    )

    assert result == {"plugin": "zsh-users/zsh-autosuggestions", "group": "core"}
    assert calls == {
        "plugin_name": "zsh-users/zsh-autosuggestions",
        "kwargs": {
            "group": "core",
            "phase": "init",
            "host": "host1",
            "order": 10,
            "before": "foo/bar",
            "after": None,
        },
    }


def test_add_plugin_requires_name() -> None:
    with pytest.raises(ValidationError, match="plugin_name is required"):
        zsh_service.add_plugin("  ")


def test_set_plugin_phase_requires_phase() -> None:
    with pytest.raises(ValidationError, match="phase is required"):
        zsh_service.set_plugin_phase("foo/bar", "")


def test_move_source_delegates_to_legacy(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: dict[str, object] = {}

    def fake_move_source(logical_name: str, **kwargs):
        calls["logical_name"] = logical_name
        calls["kwargs"] = kwargs
        return {"logical_name": logical_name, "order": 20}

    monkeypatch.setattr(zsh_service.legacy_zsh, "move_source", fake_move_source)

    result = zsh_service.move_source("sourcing/10-init.zsh", before="sourcing/20-main.zsh", scope_host="host1")

    assert result == {"logical_name": "sourcing/10-init.zsh", "order": 20}
    assert calls == {
        "logical_name": "sourcing/10-init.zsh",
        "kwargs": {
            "before": "sourcing/20-main.zsh",
            "after": None,
            "scope_host": "host1",
        },
    }


def test_set_group_enabled_delegates_to_legacy(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_set_group_enabled(group_name: str, **kwargs):
        return {"group": group_name, "enabled": kwargs["enabled"], "host": kwargs["host"]}

    monkeypatch.setattr(zsh_service.legacy_zsh, "set_group_enabled", fake_set_group_enabled)

    result = zsh_service.set_group_enabled("core", enabled=True, host="host1")

    assert result == {"group": "core", "enabled": True, "host": "host1"}


def test_rename_group_requires_new_name() -> None:
    with pytest.raises(ValidationError, match="new_name is required"):
        zsh_service.rename_group("core", "")


def test_file_not_found_is_mapped(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_remove_group(group_name: str):
        raise FileNotFoundError("missing manifest")

    monkeypatch.setattr(zsh_service.legacy_zsh, "remove_group", fake_remove_group)

    with pytest.raises(NotFoundError, match="missing manifest"):
        zsh_service.remove_group("core")


def test_permission_error_is_mapped(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_set_mode(mode: str):
        raise builtins.PermissionError("denied")

    monkeypatch.setattr(zsh_service.legacy_zsh, "set_mode", fake_set_mode)

    with pytest.raises(DotcliPermissionError, match="denied"):
        zsh_service.set_mode("groups")


def test_subprocess_error_is_mapped(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_normalize_sources(*, write_filename_prefixes: bool = False):
        raise subprocess.CalledProcessError(1, "normalize")

    monkeypatch.setattr(zsh_service.legacy_zsh, "normalize_sources", fake_normalize_sources)

    with pytest.raises(ExternalServiceError):
        zsh_service.normalize_sources(write_filename_prefixes=True)
