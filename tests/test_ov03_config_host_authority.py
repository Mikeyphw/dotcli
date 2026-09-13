from __future__ import annotations

import importlib
from pathlib import Path

import pytest

from dotcli.config_io import load_yaml_with_legacy_migration
from dotcli.config_validation import validate_dotclirc_config, validate_hosts_config
from dotcli.errors import ValidationError
from dotcli.services import dotclirc
from dotcli.services.host_lifecycle import synchronize_host_authority
from dotcli.services.hosts import metadata_from_values, plan_host_scaffold, register_host


def test_dotclirc_rejects_source_key_traversal_and_absolute_target(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unsafe path component"):
        validate_dotclirc_config(
            {"common": {"../secret": {"target": ".secret", "type": "file"}}},
            tmp_path / "dotclirc.yaml",
        )

    with pytest.raises(ValueError, match="repository-relative"):
        validate_dotclirc_config(
            {"common": {"safe/file.sh": {"target": "/root/.bad", "type": "file"}}},
            tmp_path / "dotclirc.yaml",
        )


def test_dotclirc_rejects_unsafe_filter_context_category_and_phase(tmp_path: Path) -> None:
    path = tmp_path / "dotclirc.yaml"
    base = {
        "common": {
            "safe/file.sh": {
                "target": ".safe/file.sh",
                "type": "file",
                "only_hosts": ["../bad"],
            }
        }
    }
    with pytest.raises(ValueError, match="safe host identifier"):
        validate_dotclirc_config(base, path)

    base["common"]["safe/file.sh"] = {
        "target": ".safe/file.sh",
        "type": "file",
        "contexts": ["../bad"],
    }
    with pytest.raises(ValueError, match="safe context identifier"):
        validate_dotclirc_config(base, path)

    base["common"]["safe/file.sh"] = {
        "target": ".safe/file.sh",
        "type": "file",
        "category": "arbitrary",
    }
    with pytest.raises(ValueError, match="category"):
        validate_dotclirc_config(base, path)

    base["common"]["safe/file.sh"] = {
        "target": ".safe/file.sh",
        "type": "file",
        "phase": "whenever",
    }
    with pytest.raises(ValueError, match="phase"):
        validate_dotclirc_config(base, path)


def test_hosts_schema_rejects_unknown_kind_and_wake_method(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="kind"):
        validate_hosts_config(
            {"phone": {"enabled": True, "kind": "android_phone"}},
            tmp_path / "hosts.yaml",
        )
    with pytest.raises(ValueError, match="wake_method"):
        validate_hosts_config(
            {"phone": {"enabled": True, "wake_method": "magic_packet"}},
            tmp_path / "hosts.yaml",
        )


def test_config_filename_and_dotclirc_fragment_names_are_single_safe_components(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import dotcli.paths as paths

    monkeypatch.setenv("DOTCLI_CONFIG_FILE", "../dotclirc.yaml")
    try:
        with pytest.raises(ValueError, match="safe single path component"):
            importlib.reload(paths)
    finally:
        monkeypatch.delenv("DOTCLI_CONFIG_FILE", raising=False)
        importlib.reload(paths)

    with pytest.raises(ValidationError, match="safe host identifier"):
        dotclirc.dotclirc_host_file("../evil", Path("dotfiles/bin/dotclirc.yaml"))


def test_legacy_migration_validates_before_publish_or_archive(tmp_path: Path) -> None:
    yaml_path = tmp_path / "hosts.yaml"
    legacy_path = tmp_path / "hosts.json"
    legacy_path.write_text('{"bad/host":{"enabled":true}}', encoding="utf-8")

    with pytest.raises(ValueError, match="safe host identifier"):
        load_yaml_with_legacy_migration(
            yaml_path,
            [legacy_path],
            validate_hosts_config,
        )

    assert not yaml_path.exists()
    assert legacy_path.exists()
    assert not list(tmp_path.glob("hosts.json.migrated*.bak"))


def test_register_host_update_merges_optional_metadata_and_validates_enums() -> None:
    original = {
        "phone": {
            "enabled": True,
            "user": "old",
            "ip": "10.0.0.2",
            "port": 8022,
            "home": "/home/old",
            "ssh_host": "old@phone",
            "kind": "termux",
        }
    }
    update = metadata_from_values(
        user="new",
        ip="10.0.0.3",
        port=22,
        home="/home/new",
        wake_method="wol",
    )

    merged = register_host(
        hosts_data=original,
        host_name="phone",
        metadata=update,
        update=True,
    )

    assert merged["phone"]["user"] == "new"
    assert merged["phone"]["ssh_host"] == "old@phone"
    assert merged["phone"]["kind"] == "termux"
    assert merged["phone"]["wake_method"] == "http_post"


def test_termux_scaffold_uses_kind_metadata_not_host_name(tmp_path: Path) -> None:
    result = plan_host_scaffold(
        "phone",
        dotfiles_dir=tmp_path,
        metadata={"kind": "termux"},
        dry_run=False,
    )

    assert result["created"]
    assert (tmp_path / "phone" / "tasker").exists()
    assert (tmp_path / "phone" / "sourcing" / "15-termux-shell.zsh").exists()
    assert not (tmp_path / "phone" / "sourcing" / "20-host-shell.zsh").exists()
    host_functions = (
        tmp_path / "phone" / "home_sourcing" / "functions.sh"
    ).read_text(encoding="utf-8")
    assert "alias_if_have()" in host_functions


def test_synchronize_host_authority_rejects_duplicate_metadata_conflicts() -> None:
    hosts = {
        "phone": {
            "enabled": True,
            "user": "mike",
            "ip": "10.0.0.2",
            "port": 22,
            "home": "/home/mike",
        }
    }
    dotclirc_data = {
        "common": {},
        "hosts": {
            "phone": {
                "user": "other",
                "ip": "10.0.0.2",
                "port": 22,
                "home": "/home/mike",
                "files": {},
            }
        },
    }

    with pytest.raises(ValidationError, match="metadata conflict"):
        synchronize_host_authority(hosts, dotclirc_data)


def test_synchronize_host_authority_mirrors_missing_canonical_metadata() -> None:
    hosts = {
        "phone": {
            "enabled": True,
            "user": "mike",
            "ip": "10.0.0.2",
            "port": 22,
            "home": "/home/mike",
            "kind": "remote",
        }
    }
    _, dotclirc_data = synchronize_host_authority(
        hosts,
        {"common": {}, "hosts": {"phone": {"files": {}}}},
    )

    mirrored = dotclirc_data["hosts"]["phone"]
    assert mirrored["kind"] == "remote"
    assert mirrored["user"] == "mike"
    assert mirrored["files"] == {}
