from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest

from dotcli import builder
from dotcli.config_io import dump_json
from dotcli.errors import ValidationError
from dotcli.services import dotclirc


def _snapshot(root: Path) -> dict[str, bytes | str]:
    result: dict[str, bytes | str] = {}
    if not root.exists():
        return result
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if path.is_symlink():
            result[rel] = f"link:{path.readlink()}"
        elif path.is_file():
            result[rel] = path.read_bytes()
        elif path.is_dir():
            result[rel + "/"] = "dir"
    return result


def _write_hosts(dotfiles: Path, host: str = "host1") -> None:
    (dotfiles / "bin").mkdir(parents=True, exist_ok=True)
    (dotfiles / "bin" / "hosts.yaml").write_text(
        f"{host}:\n  enabled: true\n  user: test\n  ip: 127.0.0.1\n  port: 22\n  home: /home/test\n",
        encoding="utf-8",
    )


def _write_split_config(dotfiles: Path, host: str = "host1") -> Path:
    config_path = dotfiles / "bin" / "dotclirc.yaml"
    fragments = config_path.with_suffix("")
    (fragments / "hosts").mkdir(parents=True, exist_ok=True)
    (fragments / "common.yaml").write_text("{}\n", encoding="utf-8")
    (fragments / "hosts" / f"{host}.yaml").write_text(
        "enabled: true\nfiles: {}\n",
        encoding="utf-8",
    )
    return config_path


def test_invalid_legacy_dotclirc_is_not_migrated_or_archived(tmp_path: Path) -> None:
    config_path = tmp_path / "dotclirc.yaml"
    legacy = tmp_path / "dotclirc.json"
    original = b'{"common": [], "hosts": {}}\n'
    legacy.write_bytes(original)

    with pytest.raises(ValidationError):
        dotclirc.load_dotclirc(config_path, [legacy])

    assert legacy.read_bytes() == original
    assert not config_path.exists()
    assert list(tmp_path.glob("dotclirc.json.migrated*.bak")) == []


def test_mixed_dotclirc_requires_force_and_force_uses_monolith(tmp_path: Path) -> None:
    config_path = tmp_path / "dotclirc.yaml"
    config_path.write_text(
        "common:\n  manual:\n    target: .manual\n    type: file\nhosts: {}\n",
        encoding="utf-8",
    )
    fragments = config_path.with_suffix("")
    (fragments / "hosts").mkdir(parents=True)
    (fragments / "common.yaml").write_text(
        "stale:\n  target: .stale\n  type: file\n",
        encoding="utf-8",
    )
    (fragments / "hosts" / "stalehost.yaml").write_text(
        "files: {}\n", encoding="utf-8"
    )

    with pytest.raises(ValidationError, match="--force"):
        dotclirc.split_dotclirc(config_path, [], force=False)

    result = dotclirc.split_dotclirc(config_path, [], force=True)

    assert result["changed"] is True
    assert not config_path.exists()
    merged = dotclirc.load_dotclirc(config_path, [])
    assert "manual" in merged["common"]
    assert "stale" not in merged["common"]
    assert not (fragments / "hosts" / "stalehost.yaml").exists()


def test_full_save_deletes_stale_host_fragments(tmp_path: Path) -> None:
    config_path = tmp_path / "dotclirc.yaml"
    fragments = config_path.with_suffix("")
    (fragments / "hosts").mkdir(parents=True)
    (fragments / "common.yaml").write_text("{}\n", encoding="utf-8")
    (fragments / "hosts" / "keep.yaml").write_text(
        "files: {}\n", encoding="utf-8"
    )
    stale = fragments / "hosts" / "stale.yaml"
    stale.write_text("files: {}\n", encoding="utf-8")

    dotclirc.save_dotclirc(
        {"common": {}, "hosts": {"keep": {"files": {}}}}, config_path
    )

    assert (fragments / "hosts" / "keep.yaml").exists()
    assert not stale.exists()


def test_full_save_rolls_back_every_fragment_on_late_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_path = tmp_path / "dotclirc.yaml"
    fragments = config_path.with_suffix("")
    (fragments / "hosts").mkdir(parents=True)
    (fragments / "common.yaml").write_text("old: .old\n", encoding="utf-8")
    (fragments / "hosts" / "host1.yaml").write_text(
        "files: {}\n", encoding="utf-8"
    )
    before = _snapshot(tmp_path)

    original_dump = dotclirc.dump_yaml
    calls = 0

    def fail_second(path: Path, data) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("injected host fragment failure")
        original_dump(path, data)

    monkeypatch.setattr(dotclirc, "dump_yaml", fail_second)

    with pytest.raises(OSError, match="injected"):
        dotclirc.save_dotclirc(
            {
                "common": {"new": {"target": ".new", "type": "file"}},
                "hosts": {"host1": {"files": {}}},
            },
            config_path,
        )

    assert _snapshot(tmp_path) == before


def test_normalize_legacy_flat_host_separates_metadata_from_files(tmp_path: Path) -> None:
    dotfiles = tmp_path / "dotfiles"
    (dotfiles / "host1").mkdir(parents=True)
    config = {
        "common": {},
        "hosts": {
            "host1": {
                "user": "alice",
                "port": 8022,
                "enabled": True,
                "config/app.conf": {
                    "target": ".config/app.conf",
                    "type": "file",
                },
            }
        },
    }

    normalized = builder.normalize_config(config, dotfiles)
    host = normalized["hosts"]["host1"]

    assert host["user"] == "alice"
    assert host["port"] == 8022
    assert host["enabled"] is True
    assert "user" not in host["files"]
    assert "config/app.conf" in host["files"]


def test_generate_preserves_explicit_only_common_entries(tmp_path: Path) -> None:
    dotfiles = tmp_path / "dotfiles"
    _write_hosts(dotfiles)
    existing = {
        "common": {
            "manual.conf": {
                "target": ".config/manual.conf",
                "type": "file",
            }
        },
        "hosts": {"host1": {"files": {}}},
    }
    mappings = {"common": {}, "hosts": {"host1": {}}}

    generated = builder.generate_dotsyncrc(
        dotfiles, mappings, "host1", existing
    )

    assert generated["common"]["manual.conf"]["target"] == ".config/manual.conf"


def test_scan_files_uses_explicit_repository_root(tmp_path: Path, monkeypatch) -> None:
    default = tmp_path / "default"
    alternate = tmp_path / "alternate"
    (default / "common" / "config").mkdir(parents=True)
    (default / "common" / "config" / "wrong.txt").write_text("wrong")
    (alternate / "common" / "config").mkdir(parents=True)
    (alternate / "common" / "config" / "right.txt").write_text("right")
    _write_hosts(alternate)
    monkeypatch.setattr(builder, "DOTFILES_DIR", default)

    result = builder.scan_files(alternate, "host1", read_only=True)

    assert "config" in result["common"]
    assert not any("wrong" in key for key in result["common"])


def test_malformed_ignore_config_fails_closed(tmp_path: Path) -> None:
    dotfiles = tmp_path / "dotfiles"
    dotfiles.mkdir()
    (dotfiles / ".dotignore.yaml").write_text(
        "common:\n  mapping: not-a-list\n", encoding="utf-8"
    )

    with pytest.raises(ValueError, match="Invalid configuration"):
        builder.load_ignore_patterns(dotfiles, "host1", read_only=True)


def test_sourcing_ignore_rules_are_applied_to_sourcing_scan(tmp_path: Path) -> None:
    dotfiles = tmp_path / "dotfiles"
    sourcing = dotfiles / "common" / "sourcing"
    sourcing.mkdir(parents=True)
    (sourcing / "keep.zsh").write_text("echo keep\n", encoding="utf-8")
    (sourcing / "skip.zsh").write_text("echo skip\n", encoding="utf-8")
    (dotfiles / ".dotignore.yaml").write_text(
        "common:\n  mapping: []\n  sourcing:\n    - sourcing/skip.zsh\nhosts: {}\n",
        encoding="utf-8",
    )

    result = builder.scan_files(dotfiles, "host1", read_only=True)

    assert "sourcing/keep.zsh" in result["common"]
    assert "sourcing/skip.zsh" not in result["common"]


def test_nested_sourcing_files_keep_distinct_identity_and_targets(tmp_path: Path) -> None:
    dotfiles = tmp_path / "dotfiles"
    for group in ("a", "b"):
        path = dotfiles / "common" / "sourcing" / group
        path.mkdir(parents=True, exist_ok=True)
        (path / "init.zsh").write_text(f"echo {group}\n", encoding="utf-8")

    result = builder.scan_files(dotfiles, "host1", read_only=True)
    common = result["common"]

    assert common["sourcing/a/init.zsh"]["target"] == ".common-env/a/init.zsh"
    assert common["sourcing/b/init.zsh"]["target"] == ".common-env/b/init.zsh"
    manifest = builder._build_sourcing_manifest(common, "host1")
    assert len(manifest) == 2
    assert len({item["target"] for item in manifest}) == 2


def _write_matching_state(dotfiles: Path, host: str, state_path: Path, generated: Path) -> None:
    current = generated / "current.zsh"
    current.parent.mkdir(parents=True, exist_ok=True)
    current.write_text(
        "# Generated by dotcli. Do not edit.\n"
        f"DOTCLI_RUNTIME_HOST={host}\n"
        "DOTCLI_RUNTIME_CONTEXT_FILE=ctx-user.zsh\n",
        encoding="utf-8",
    )
    host_root = dotfiles / host
    host_root.mkdir(parents=True, exist_ok=True)
    (host_root / "sourcing.sh").write_text(
        "#!/usr/bin/env zsh\n"
        "_dotcli_current=\"${XDG_CONFIG_HOME:-$HOME/.config}/dotcli/generated/zsh/current.zsh\"\n"
        "source \"$_dotcli_current\"\n",
        encoding="utf-8",
    )
    dump_json(state_path, builder._expected_builder_state(dotfiles, [host]))


def test_incremental_state_detects_source_deletion(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dotfiles = tmp_path / "dotfiles"
    source = dotfiles / "common" / "config" / "demo.txt"
    source.parent.mkdir(parents=True)
    source.write_text("one\n", encoding="utf-8")
    _write_hosts(dotfiles)
    _write_split_config(dotfiles)
    state_path = tmp_path / "state.json"
    generated = tmp_path / "generated"
    monkeypatch.setattr(builder, "generated_shell_file", lambda name: generated / name)
    monkeypatch.setattr(builder, "generated_shell_dir", lambda: generated)
    _write_matching_state(dotfiles, "host1", state_path, generated)
    args = argparse.Namespace(refresh=False, update=False)

    assert not builder.should_build_for_hosts(args, dotfiles, ["host1"], state_path)
    source.unlink()
    assert builder.should_build_for_hosts(args, dotfiles, ["host1"], state_path)


def test_incremental_state_tracks_split_fragment_content(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dotfiles = tmp_path / "dotfiles"
    (dotfiles / "common").mkdir(parents=True)
    _write_hosts(dotfiles)
    config_path = _write_split_config(dotfiles)
    state_path = tmp_path / "state.json"
    generated = tmp_path / "generated"
    monkeypatch.setattr(builder, "generated_shell_file", lambda name: generated / name)
    monkeypatch.setattr(builder, "generated_shell_dir", lambda: generated)
    _write_matching_state(dotfiles, "host1", state_path, generated)
    args = argparse.Namespace(refresh=False, update=False)

    assert not builder.should_build_for_hosts(args, dotfiles, ["host1"], state_path)
    common_fragment = config_path.with_suffix("") / "common.yaml"
    common_fragment.write_text(
        "manual:\n  target: .manual\n  type: file\n", encoding="utf-8"
    )
    assert builder.should_build_for_hosts(args, dotfiles, ["host1"], state_path)
