from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from dotcli import builder, config_io, paths


def _assert_no_temp_files(directory: Path, target_name: str) -> None:
    assert not list(directory.glob(f".{target_name}.*.tmp"))


def test_yaml_serialization_failure_leaves_existing_file_byte_identical(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "config.yaml"
    before = b"old: value\n"
    target.write_bytes(before)

    def fail_dump(*args, **kwargs):
        raise ValueError("serialize failed")

    monkeypatch.setattr(config_io._yaml, "dump", fail_dump)
    with pytest.raises(ValueError, match="serialize failed"):
        config_io.dump_yaml(target, {"new": "value"})

    assert target.read_bytes() == before
    _assert_no_temp_files(tmp_path, target.name)


def test_atomic_write_failure_leaves_existing_file_byte_identical(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "config.yaml"
    before = b"old: value\n"
    target.write_bytes(before)

    def partial_then_fail(handle, text: str) -> None:
        handle.write(text[:3])
        handle.flush()
        raise OSError("disk full")

    monkeypatch.setattr(config_io, "_write_text_and_sync", partial_then_fail)
    with pytest.raises(OSError, match="disk full"):
        config_io.dump_yaml(target, {"new": "value"})

    assert target.read_bytes() == before
    _assert_no_temp_files(tmp_path, target.name)


def test_fsync_failure_leaves_existing_file_byte_identical(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "config.yaml"
    before = b"old: value\n"
    target.write_bytes(before)

    def fail_fsync(fd: int) -> None:
        raise OSError("fsync failed")

    monkeypatch.setattr(config_io.os, "fsync", fail_fsync)
    with pytest.raises(OSError, match="fsync failed"):
        config_io.dump_yaml(target, {"new": "value"})

    assert target.read_bytes() == before
    _assert_no_temp_files(tmp_path, target.name)


def test_replace_failure_leaves_existing_file_byte_identical(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "state.json"
    before = b'{"old": true}\n'
    target.write_bytes(before)

    def fail_replace(src, dst) -> None:
        raise OSError("replace failed")

    monkeypatch.setattr(config_io.os, "replace", fail_replace)
    with pytest.raises(OSError, match="replace failed"):
        config_io.dump_json(target, {"new": True})

    assert target.read_bytes() == before
    _assert_no_temp_files(tmp_path, target.name)


def test_atomic_yaml_and_json_success_are_complete_parseable_and_preserve_mode(
    tmp_path: Path,
) -> None:
    yaml_path = tmp_path / "config.yaml"
    yaml_path.write_text("old: true\n", encoding="utf-8")
    yaml_path.chmod(0o640)
    config_io.dump_yaml(yaml_path, {"new": "value"})
    assert config_io.load_yaml(yaml_path)["new"] == "value"
    assert yaml_path.stat().st_mode & 0o777 == 0o640

    json_path = tmp_path / "state.json"
    config_io.dump_json(json_path, {"ok": True})
    assert json.loads(json_path.read_text(encoding="utf-8")) == {"ok": True}
    assert json_path.read_bytes().endswith(b"\n")


def test_state_file_uses_xdg_namespace_and_separates_repositories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    xdg = tmp_path / "state-home"
    monkeypatch.setenv("XDG_STATE_HOME", str(xdg))
    repo_a = tmp_path / "repo-a" / "dotfiles"
    repo_b = tmp_path / "repo-b" / "dotfiles"

    state_a = paths.state_file(repo_a)
    state_b = paths.state_file(repo_b)

    assert state_a.parent == xdg / "dotcli" / "builder"
    assert state_b.parent == xdg / "dotcli" / "builder"
    assert state_a != state_b
    assert state_a.name.endswith(".json")
    assert state_b.name.endswith(".json")


def test_state_file_fallback_is_dotcli_owned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    state = paths.state_file(tmp_path / "repo", home=tmp_path / "home")
    assert state.is_relative_to(
        tmp_path / "home" / ".local" / "state" / "dotcli" / "builder"
    )
    assert state != tmp_path / "home" / ".state.json"


def test_legacy_builder_state_migrates_atomically_and_is_archived(
    tmp_path: Path,
) -> None:
    legacy = tmp_path / ".state.json"
    destination = tmp_path / "xdg" / "dotcli" / "builder" / "repo.json"
    legacy_state = {
        "common": 1.0,
        "host": 2.0,
        "__hosts_config__": 3.0,
        "__ignore_config__": 4.0,
        "__generated_config__": 5.0,
    }
    legacy.write_text(json.dumps(legacy_state), encoding="utf-8")

    result = builder.migrate_legacy_builder_state(destination, legacy)

    assert result == destination
    assert config_io.load_json(destination) == legacy_state
    assert not legacy.exists()
    assert (tmp_path / ".state.json.migrated.bak").exists()


def test_unrelated_global_state_file_is_never_claimed(tmp_path: Path) -> None:
    legacy = tmp_path / ".state.json"
    destination = tmp_path / "xdg" / "dotcli" / "builder" / "repo.json"
    original = b'{"unrelated_app": {"status": "ok"}}\n'
    legacy.write_bytes(original)

    builder.migrate_legacy_builder_state(destination, legacy)

    assert not destination.exists()
    assert legacy.read_bytes() == original
    assert not list(tmp_path.glob(".state.json.migrated*.bak"))


def test_migration_write_failure_preserves_legacy_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    legacy = tmp_path / ".state.json"
    destination = tmp_path / "new" / "state.json"
    state = {
        "__hosts_config__": 1,
        "__ignore_config__": 2,
        "__generated_config__": 3,
    }
    original = json.dumps(state).encode()
    legacy.write_bytes(original)

    def fail_dump(path, data, **kwargs):
        raise OSError("write failed")

    monkeypatch.setattr(builder, "dump_json", fail_dump)
    with pytest.raises(OSError, match="write failed"):
        builder.migrate_legacy_builder_state(destination, legacy)

    assert legacy.read_bytes() == original
    assert not destination.exists()


def test_builder_state_save_uses_atomic_json_writer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[Path, dict]] = []

    def record(path: Path, data: dict, **kwargs) -> None:
        calls.append((path, data))

    monkeypatch.setattr(builder, "dump_json", record)
    target = tmp_path / "state.json"
    state = {"common": 1.0}
    builder._save_builder_state(target, state)
    assert calls == [(target, state)]
