from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from dotcli import bin_manager, builder, completion_manager, host_resolution, paths, zsh
from dotcli.config_validation import (
    validate_aliases_config,
    validate_binaries_config,
    validate_completions_config,
    validate_dotclirc_config,
    validate_env_config,
    validate_hosts_config,
    validate_tools_config,
    validate_zsh_plugins_config,
)
from dotcli.errors import ValidationError
from dotcli.invariants import (
    confined_path,
    enabled_host_names,
    safe_relative_path,
    validate_host_id,
)
from dotcli.services import binaries as binary_service
from dotcli.services import completions as completion_service
from dotcli.services.hosts import (
    metadata_from_values,
    plan_host_scaffold,
    register_host,
)
from dotcli.services.symlinks import resolve_target_hosts


def test_host_identifier_rejects_traversal_absolute_and_non_string() -> None:
    for value in ("../outside", "/tmp/host", "a/b", "a\\b", ".", "..", "", 7):
        with pytest.raises(ValueError):
            validate_host_id(value)


def test_hosts_schema_rejects_normalization_collisions_and_bad_ports(
    tmp_path: Path,
) -> None:
    path = tmp_path / "hosts.yaml"
    with pytest.raises(ValueError, match="collide"):
        validate_hosts_config({"mike-work": {}, "mike_work": {}}, path)
    for port in (True, False, 0, -1, 65536):
        with pytest.raises(ValueError, match="port"):
            validate_hosts_config({"host": {"port": port}}, path)
        with pytest.raises(ValueError, match="port"):
            validate_dotclirc_config(
                {"common": {}, "hosts": {"host": {"port": port, "files": {}}}}, path
            )


def test_host_metadata_builder_rejects_bool_and_out_of_range_ports() -> None:
    for port in (True, 0, 65536):
        with pytest.raises(ValidationError, match="port"):
            metadata_from_values(user="u", ip="127.0.0.1", port=port, home="/home/u")
    with pytest.raises(ValidationError, match="wake_port"):
        metadata_from_values(
            user="u", ip="127.0.0.1", port=22, home="/home/u", wake_port=True
        )


def test_host_scaffold_and_registration_reject_path_like_host(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    with pytest.raises(ValidationError):
        plan_host_scaffold("../outside", dotfiles_dir=tmp_path / "dotfiles")
    assert not outside.exists()
    with pytest.raises(ValidationError):
        register_host(hosts_data={}, host_name="../outside", metadata={})


def test_safe_relative_path_and_confined_path_reject_escape_and_symlink_root(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    for value in ("../outside", "/tmp/outside", "a/../../outside", "a\\outside"):
        with pytest.raises(ValueError):
            safe_relative_path(value)
    (root / "link").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="outside"):
        confined_path(root, "link/payload")


def test_binary_and_completion_schema_confine_sources_and_names(tmp_path: Path) -> None:
    path = tmp_path / "manifest.yaml"
    with pytest.raises(ValueError):
        validate_binaries_config(
            {
                "binaries": {
                    "../escape": {
                        "asset_kind": "binary",
                        "scope": "common",
                        "source_path": "common/bin/x",
                    }
                }
            },
            path,
        )
    with pytest.raises(ValueError):
        validate_binaries_config(
            {
                "binaries": {
                    "ok": {
                        "asset_kind": "binary",
                        "scope": "common",
                        "source_path": "../escape",
                        "target_name": "ok",
                    }
                }
            },
            path,
        )
    with pytest.raises(ValueError):
        validate_completions_config(
            {
                "completions": {
                    "ok": {
                        "scope": "common",
                        "target_name": "ok",
                        "source_path": "../escape",
                        "kind": "zsh",
                    }
                }
            },
            path,
        )


def test_runtime_asset_path_resolution_rejects_symlink_escape(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    outside = tmp_path / "outside"
    repo.mkdir()
    outside.mkdir()
    (repo / "link").symlink_to(outside, target_is_directory=True)
    monkeypatch.setattr(bin_manager, "DOTFILES_DIR", repo)
    monkeypatch.setattr(completion_manager, "DOTFILES_DIR", repo)
    with pytest.raises(ValueError, match="outside"):
        bin_manager._resolve_entry_path(
            {"asset_kind": "binary", "source_path": "link/bin"}
        )
    with pytest.raises(ValueError, match="outside"):
        completion_manager._resolve_entry_path({"source_path": "link/_tool"})


def test_mutation_names_and_generated_contexts_are_single_component() -> None:
    with pytest.raises(ValueError):
        bin_manager.add_binary("../escape")
    with pytest.raises(ValueError):
        completion_manager.add_completion("../escape", target_name="tool")
    with pytest.raises(ValueError):
        paths.generated_shell_file("../escape.zsh")


def test_service_path_validation_rejects_empty_before_path_coercion() -> None:
    for require_path in (
        binary_service._require_path,
        completion_service._require_path,
    ):
        for value in ("", "   "):
            with pytest.raises(ValidationError, match="required"):
                require_path(value)
        assert require_path(Path(".")) == Path(".")
        assert require_path(".") == Path(".")


def test_shell_schema_requires_host_for_host_scope_and_valid_env_name(
    tmp_path: Path,
) -> None:
    path = tmp_path / "shell.yaml"
    with pytest.raises(ValueError, match="host"):
        validate_aliases_config(
            {"aliases": {"x": {"scope": "host", "name": "x", "value": "true"}}},
            path,
        )
    with pytest.raises(ValueError, match="shell variable"):
        validate_env_config(
            {"env": {"bad": {"scope": "common", "name": "BAD-NAME", "value": "x"}}},
            path,
        )


def test_plugin_detect_env_and_tool_exports_require_shell_variable_names(
    tmp_path: Path,
) -> None:
    path = tmp_path / "zsh_plugins.yaml"
    bad_plugins = {
        "mode": "groups",
        "default_group": "g",
        "groups": {
            "g": {
                "order": 10,
                "plugins": [
                    {
                        "plugin": "owner/repo",
                        "order": 10,
                        "detect": {"env": {"BAD-NAME": "1"}},
                    }
                ],
            }
        },
    }
    with pytest.raises(ValueError, match="shell variable"):
        validate_zsh_plugins_config(bad_plugins, path)

    bad_tools = {
        "tools": {
            "tool": {
                "phase": "completion",
                "order": 10,
                "init": {"mode": "export", "exports": {"BAD-NAME": "value"}},
            }
        }
    }
    with pytest.raises(ValueError, match="shell variable"):
        validate_tools_config(bad_tools, tmp_path / "tools.yaml")


def test_tool_export_renderer_treats_values_as_literals() -> None:
    lines = zsh._render_tool_init(
        {
            "init": {
                "mode": "export",
                "exports": {"SAFE_NAME": 'quote" back\\slash $HOME'},
            }
        }
    )
    assert lines == ["export SAFE_NAME='quote\" back\\slash $HOME'"]


def test_automatic_host_detection_ignores_disabled_but_explicit_override_can_select_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hosts = {"work-host": {"enabled": False}, "peer_host": {"enabled": True}}
    monkeypatch.setattr(host_resolution, "_configured_hosts", lambda: hosts)
    monkeypatch.setattr(host_resolution, "_hostname_command", lambda: "work-host")
    monkeypatch.setenv("HOSTNAME", "work-host")
    monkeypatch.delenv("DOTCLI_HOST", raising=False)
    monkeypatch.delenv("TERMUX_VERSION", raising=False)
    assert host_resolution.get_host() == "unknown"

    monkeypatch.setenv("DOTCLI_HOST", "work.host")
    details = host_resolution.host_detection_details()
    assert details["resolved_host"] == "work-host"
    assert details["reason"] == "DOTCLI_HOST"


def test_enabled_host_policy_is_shared_by_builder_symlinks_and_completion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hosts = {"enabled": {"enabled": True}, "disabled": {"enabled": False}}
    monkeypatch.setattr(builder, "_load_hosts_config", lambda: hosts)
    assert builder.get_hosts() == ["enabled"]
    assert enabled_host_names(hosts) == ["enabled"]

    config = {"hosts": hosts}
    assert resolve_target_hosts(
        config, host=None, all_hosts=True, hosts=None, current_host="enabled"
    ) == ["enabled"]
    assert resolve_target_hosts(
        config, host="disabled", all_hosts=False, hosts=None, current_host="enabled"
    ) == ["disabled"]

    monkeypatch.setattr(zsh, "_load_hosts_config", lambda: hosts)
    assert zsh.completion_candidates("hosts") == ["enabled"]
    assert zsh.completion_candidates("managed_hosts") == ["disabled", "enabled"]


def test_builder_does_not_reenable_current_host_when_every_host_is_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        builder, "_load_hosts_config", lambda: {"disabled": {"enabled": False}}
    )
    monkeypatch.setattr(builder, "get_host", lambda: "disabled")
    assert builder.get_hosts() == []
