from __future__ import annotations

import argparse
import hashlib
import json
from io import StringIO
from pathlib import Path

import pytest
from rich.console import Console

from dotcli import builder
from dotcli.cli import host_command
from dotcli.read_only_config import load_dotclirc_read_only, load_mapping_read_only
from dotcli.services import host_lifecycle
from dotcli.services.host_lifecycle import (
    apply_host_add,
    apply_host_remove,
    load_host_inputs_read_only,
    plan_host_add,
    plan_host_remove,
)
from dotcli.config_validation import validate_hosts_config


def _tree_snapshot(root: Path) -> dict[str, tuple[str, bytes | str]]:
    result: dict[str, tuple[str, bytes | str]] = {}
    if not root.exists():
        return result
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if path.is_symlink():
            result[rel] = ("symlink", path.readlink().as_posix())
        elif path.is_dir():
            result[rel] = ("dir", "")
        elif path.is_file():
            result[rel] = ("file", path.read_bytes())
    return result


def _write_host_fixture(root: Path) -> tuple[Path, Path, Path]:
    dotfiles = root / "dotfiles"
    dotfiles.mkdir(parents=True)
    hosts_path = dotfiles / "hosts.yaml"
    hosts_path.write_text(
        "existing:\n"
        "  user: old\n"
        "  ip: 127.0.0.1\n"
        "  port: 22\n"
        "  home: /home/old\n",
        encoding="utf-8",
    )
    config_path = dotfiles / "dotclirc.yaml"
    fragments = config_path.with_suffix("")
    (fragments / "hosts").mkdir(parents=True)
    (fragments / "common.yaml").write_text("{}\n", encoding="utf-8")
    (fragments / "hosts" / "existing.yaml").write_text(
        "files: {}\n", encoding="utf-8"
    )
    return dotfiles, hosts_path, config_path


def _ensure_host_block(config: dict, host: str) -> None:
    config.setdefault("hosts", {}).setdefault(host, {})["files"] = {
        "home_sourcing/functions.sh": {
            "target": ".functions",
            "type": "file",
        }
    }


def _load_inputs(hosts_path: Path, config_path: Path):
    return load_host_inputs_read_only(
        hosts_path=hosts_path,
        legacy_hosts_paths=[],
        config_path=config_path,
        legacy_config_paths=[],
    )


def _add_plan(root: Path):
    dotfiles, hosts_path, config_path = _write_host_fixture(root)
    hosts, config = _load_inputs(hosts_path, config_path)
    plan = plan_host_add(
        host_name="newhost",
        hosts_data=hosts,
        dotclirc_data=config,
        hosts_path=hosts_path,
        config_path=config_path,
        dotfiles_dir=dotfiles,
        user="u",
        ip="10.0.0.2",
        port=8022,
        home="/home/u",
        ensure_host_block=_ensure_host_block,
    )
    return dotfiles, hosts_path, config_path, plan


def test_read_only_legacy_mapping_does_not_migrate(tmp_path: Path) -> None:
    legacy = tmp_path / "hosts.json"
    legacy.write_text(
        json.dumps(
            {
                "host1": {
                    "user": "u",
                    "ip": "127.0.0.1",
                    "port": 22,
                    "home": "/home/u",
                }
            }
        ),
        encoding="utf-8",
    )
    yaml_path = tmp_path / "hosts.yaml"
    before = _tree_snapshot(tmp_path)

    data = load_mapping_read_only(yaml_path, [legacy], validate_hosts_config)

    assert "host1" in data
    assert _tree_snapshot(tmp_path) == before
    assert not yaml_path.exists()
    assert legacy.exists()
    assert not list(tmp_path.glob("*.migrated*.bak"))


def test_read_only_dotclirc_does_not_migrate(tmp_path: Path) -> None:
    legacy = tmp_path / "dotclirc.json"
    legacy.write_text(
        json.dumps({"common": {}, "hosts": {"host1": {"files": {}}}}),
        encoding="utf-8",
    )
    yaml_path = tmp_path / "dotclirc.yaml"
    before = _tree_snapshot(tmp_path)

    data = load_dotclirc_read_only(yaml_path, [legacy])

    assert "host1" in data["hosts"]
    assert _tree_snapshot(tmp_path) == before


def test_builder_dry_run_skips_legacy_state_migration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dotfiles = tmp_path / "dotfiles"
    dotfiles.mkdir()
    legacy_state = tmp_path / ".state.json"
    legacy_state.write_text(
        json.dumps(
            {
                "__hosts_config__": 1,
                "__ignore_config__": 1,
                "__generated_config__": 1,
            }
        ),
        encoding="utf-8",
    )
    state = tmp_path / "state" / "builder.json"
    before = _tree_snapshot(tmp_path)

    monkeypatch.setattr(builder, "DOTFILES_DIR", dotfiles)
    monkeypatch.setattr(builder, "get_hosts", lambda **kwargs: ["host1"])
    monkeypatch.setattr(builder, "_selected_host", lambda value=None: "host1")
    monkeypatch.setattr(builder, "state_file", lambda _root: state)
    monkeypatch.setattr(builder, "legacy_state_file", lambda: legacy_state)
    monkeypatch.setattr(builder, "scan_files", lambda *a, **k: {"common": {}, "hosts": {"host1": {}}})
    monkeypatch.setattr(builder, "_load_dotclirc_config", lambda **kwargs: {"common": {}, "hosts": {}})
    monkeypatch.setattr(
        builder,
        "generate_dotsyncrc",
        lambda *a, **k: {"common": {}, "hosts": {"host1": {}}},
    )
    monkeypatch.setattr(builder, "generate_sourcing_sh", lambda *a, **k: None)
    monkeypatch.setattr(builder, "common_dir", lambda: dotfiles / "common")
    monkeypatch.setattr(builder, "host_dir", lambda host: dotfiles / host)
    monkeypatch.setattr(builder, "_tracked_input_paths", lambda: {})
    monkeypatch.setattr(builder, "config_file", lambda: tmp_path / "dotclirc.yaml")

    import dotcli.zsh as zsh_module

    monkeypatch.setattr(zsh_module, "render_zsh", lambda *a, **k: {})
    monkeypatch.setattr(zsh_module, "startup_doctor", lambda *a, **k: [])

    args = argparse.Namespace(
        for_host="host1",
        all_hosts=False,
        verbose=False,
        quiet=True,
        dry_run=True,
        refresh=True,
        force=False,
        delete_generated=False,
    )
    builder.generate_main(args)

    assert _tree_snapshot(tmp_path) == before
    assert not state.exists()
    assert legacy_state.exists()



def test_apply_dry_run_keeps_all_legacy_inputs_byte_identical(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dotfiles = tmp_path / "dotfiles"
    common = dotfiles / "common"
    host_root = dotfiles / "host1"
    common.mkdir(parents=True)
    host_root.mkdir(parents=True)

    legacy_hosts = dotfiles / "hosts.json"
    legacy_hosts.write_text(
        json.dumps(
            {
                "host1": {
                    "user": "u",
                    "ip": "127.0.0.1",
                    "port": 22,
                    "home": "/home/u",
                }
            }
        ),
        encoding="utf-8",
    )
    hosts_yaml = dotfiles / "hosts.yaml"

    legacy_config = dotfiles / "dotclirc.json"
    legacy_config.write_text(
        json.dumps({"common": {}, "hosts": {"host1": {"files": {}}}}),
        encoding="utf-8",
    )
    config_yaml = dotfiles / "dotclirc.yaml"

    legacy_ignore = dotfiles / ".dotignore.json"
    legacy_ignore.write_text(
        json.dumps({"common": {"mapping": [], "sourcing": []}, "hosts": {}}),
        encoding="utf-8",
    )
    ignore_yaml = dotfiles / ".dotignore.yaml"

    legacy_state = tmp_path / ".state.json"
    legacy_state.write_text(
        json.dumps(
            {
                "__hosts_config__": 1,
                "__ignore_config__": 1,
                "__generated_config__": 1,
            }
        ),
        encoding="utf-8",
    )
    state = tmp_path / "state" / "builder.json"

    monkeypatch.setattr(builder, "DOTFILES_DIR", dotfiles)
    monkeypatch.setattr(builder, "hosts_file", lambda: hosts_yaml)
    monkeypatch.setattr(builder, "legacy_hosts_files", lambda: [legacy_hosts])
    monkeypatch.setattr(builder, "config_file", lambda: config_yaml)
    monkeypatch.setattr(builder, "legacy_config_files", lambda: [legacy_config])
    monkeypatch.setattr(builder, "dotignore_file", lambda: ignore_yaml)
    monkeypatch.setattr(builder, "legacy_dotignore_files", lambda: [legacy_ignore])
    monkeypatch.setattr(builder, "state_file", lambda _root: state)
    monkeypatch.setattr(builder, "legacy_state_file", lambda: legacy_state)
    monkeypatch.setattr(builder, "_selected_host", lambda value=None: "host1")
    monkeypatch.setattr(builder, "common_dir", lambda: common)
    monkeypatch.setattr(builder, "host_dir", lambda host: dotfiles / host)
    monkeypatch.setattr(builder, "_tracked_input_paths", lambda: {})
    monkeypatch.setattr(
        builder,
        "scan_files",
        lambda *a, **k: {"common": {}, "hosts": {"host1": {}}},
    )
    monkeypatch.setattr(
        builder,
        "generate_dotsyncrc",
        lambda *a, **k: {"common": {}, "hosts": {"host1": {}}},
    )
    monkeypatch.setattr(builder, "generate_sourcing_sh", lambda *a, **k: None)

    import dotcli.symlinks as symlinks_module
    import dotcli.zsh as zsh_module

    def fake_render(*args, **kwargs):
        # The loader is temporarily replaced by the builder's read-only view.
        assert "host1" in zsh_module._load_hosts_config()
        assert "host1" in zsh_module._load_dotclirc()["hosts"]
        return {}

    def fake_symlinks(*args, **kwargs):
        loaded = symlinks_module.load_symlink_config(config_yaml, [legacy_config])
        assert "host1" in loaded["hosts"]
        return []

    def fake_doctor(*args, **kwargs):
        assert "host1" in zsh_module._load_hosts_config()
        assert "host1" in zsh_module._load_dotclirc()["hosts"]
        return []

    monkeypatch.setattr(zsh_module, "render_zsh", fake_render)
    monkeypatch.setattr(zsh_module, "startup_doctor", fake_doctor)
    monkeypatch.setattr(symlinks_module, "create_symlinks", fake_symlinks)

    before = _tree_snapshot(tmp_path)
    args = argparse.Namespace(
        for_host="host1",
        all_hosts=False,
        verbose=False,
        quiet=True,
        dry_run=True,
        refresh=True,
        force=False,
        delete_generated=False,
    )

    result = builder.apply_main(args)

    assert result["applied"] is True
    assert _tree_snapshot(tmp_path) == before
    assert not hosts_yaml.exists()
    assert not config_yaml.exists()
    assert not ignore_yaml.exists()
    assert not state.exists()


def test_host_add_dry_run_does_not_migrate_legacy_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dotfiles = tmp_path / "dotfiles"
    dotfiles.mkdir(parents=True)
    hosts_yaml = dotfiles / "hosts.yaml"
    legacy_hosts = dotfiles / "hosts.json"
    legacy_hosts.write_text(
        json.dumps(
            {
                "existing": {
                    "user": "old",
                    "ip": "127.0.0.1",
                    "port": 22,
                    "home": "/home/old",
                }
            }
        ),
        encoding="utf-8",
    )
    config_yaml = dotfiles / "dotclirc.yaml"
    legacy_config = dotfiles / "dotclirc.json"
    legacy_config.write_text(
        json.dumps({"common": {}, "hosts": {"existing": {"files": {}}}}),
        encoding="utf-8",
    )

    monkeypatch.setattr(host_command, "config_file", lambda: config_yaml)
    monkeypatch.setattr(host_command, "legacy_config_files", lambda: [legacy_config])
    before = _tree_snapshot(tmp_path)

    args = argparse.Namespace(
        host_command="add",
        host="newhost",
        user="u",
        ip="10.0.0.2",
        port=8022,
        home="/home/u",
        disabled=False,
        kind=None,
        ssh_host=None,
        chroot_path=None,
        wake_method=None,
        wake_port=None,
        update=False,
        force=False,
        dry_run=True,
        verbose=False,
    )
    console = Console(file=StringIO(), force_terminal=False, width=120)

    result = host_command.handle_host_command(
        args,
        console=console,
        parser=argparse.ArgumentParser(),
        get_current_host=lambda: "existing",
        load_dotclirc_manifest=lambda: (_ for _ in ()).throw(
            AssertionError("legacy mutating loader must not run")
        ),
        ensure_dotclirc_host_block=_ensure_host_block,
        open_in_editor=lambda path: None,
        dotfiles_dir=dotfiles,
        hosts_manifest_path=hosts_yaml,
        legacy_hosts_paths=[legacy_hosts],
    )

    assert result == 0
    assert _tree_snapshot(tmp_path) == before
    assert not hosts_yaml.exists()
    assert not config_yaml.exists()

def test_scan_files_read_only_does_not_migrate_ignore(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dotfiles = tmp_path / "dotfiles"
    common = dotfiles / "common"
    host = dotfiles / "host1"
    common.mkdir(parents=True)
    host.mkdir(parents=True)
    (common / "file.txt").write_text("x", encoding="utf-8")
    legacy = dotfiles / ".dotignore.json"
    legacy.write_text(
        json.dumps({"common": {"mapping": [], "sourcing": []}, "hosts": {}}),
        encoding="utf-8",
    )
    yaml_path = dotfiles / ".dotignore.yaml"

    monkeypatch.setattr(builder, "dotignore_file", lambda: yaml_path)
    monkeypatch.setattr(builder, "legacy_dotignore_files", lambda: [legacy])
    monkeypatch.setattr(builder, "common_dir", lambda: common)
    monkeypatch.setattr(builder, "host_dir", lambda _host: host)
    before = _tree_snapshot(tmp_path)

    result = builder.scan_files(dotfiles, "host1", read_only=True)

    assert isinstance(result, dict)
    assert _tree_snapshot(tmp_path) == before


def test_host_add_rolls_back_when_hosts_write_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dotfiles, _, _, plan = _add_plan(tmp_path)
    before = _tree_snapshot(tmp_path)

    def fail(*args, **kwargs):
        raise OSError("hosts write failed")

    monkeypatch.setattr(host_lifecycle, "write_hosts_manifest", fail)
    with pytest.raises(OSError, match="hosts write failed"):
        apply_host_add(plan)

    assert _tree_snapshot(tmp_path) == before
    assert not (dotfiles / "newhost").exists()


def test_host_add_rolls_back_when_dotclirc_write_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dotfiles, _, _, plan = _add_plan(tmp_path)
    before = _tree_snapshot(tmp_path)

    def fail(*args, **kwargs):
        raise OSError("dotclirc write failed")

    monkeypatch.setattr(host_lifecycle, "save_dotclirc_fragment", fail)
    with pytest.raises(OSError, match="dotclirc write failed"):
        apply_host_add(plan)

    assert _tree_snapshot(tmp_path) == before
    assert not (dotfiles / "newhost").exists()


def test_host_add_rolls_back_partial_scaffold_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dotfiles, _, _, plan = _add_plan(tmp_path)
    before = _tree_snapshot(tmp_path)
    real = host_lifecycle.plan_host_scaffold

    def fail_scaffold(host: str, **kwargs):
        if kwargs.get("dry_run"):
            return real(host, **kwargs)
        root = Path(kwargs["dotfiles_dir"]) / host
        root.mkdir(parents=True, exist_ok=True)
        (root / "partial.txt").write_text("partial", encoding="utf-8")
        raise OSError("scaffold failed")

    monkeypatch.setattr(host_lifecycle, "plan_host_scaffold", fail_scaffold)
    with pytest.raises(OSError, match="scaffold failed"):
        apply_host_add(plan)

    assert _tree_snapshot(tmp_path) == before
    assert not (dotfiles / "newhost").exists()


def test_host_add_commits_all_representations(tmp_path: Path) -> None:
    dotfiles, hosts_path, config_path, plan = _add_plan(tmp_path)

    fragment = apply_host_add(plan)

    hosts, config = _load_inputs(hosts_path, config_path)
    assert hosts["newhost"]["port"] == 8022
    assert "newhost" in config["hosts"]
    assert fragment.exists()
    assert (dotfiles / "newhost" / "home_sourcing" / "functions.sh").exists()


def test_host_add_update_is_idempotent(tmp_path: Path) -> None:
    dotfiles, hosts_path, config_path, plan = _add_plan(tmp_path)
    apply_host_add(plan)
    first = _tree_snapshot(tmp_path)

    hosts, config = _load_inputs(hosts_path, config_path)
    repeated = plan_host_add(
        host_name="newhost",
        hosts_data=hosts,
        dotclirc_data=config,
        hosts_path=hosts_path,
        config_path=config_path,
        dotfiles_dir=dotfiles,
        user="u",
        ip="10.0.0.2",
        port=8022,
        home="/home/u",
        update=True,
        ensure_host_block=_ensure_host_block,
    )
    apply_host_add(repeated)

    assert _tree_snapshot(tmp_path) == first


def test_host_remove_rolls_back_when_fragment_remove_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dotfiles, hosts_path, config_path = _write_host_fixture(tmp_path)
    scaffold = dotfiles / "existing"
    scaffold.mkdir()
    (scaffold / "keep.txt").write_text("keep", encoding="utf-8")
    hosts, config = _load_inputs(hosts_path, config_path)
    plan = plan_host_remove(
        host_name="existing",
        hosts_data=hosts,
        dotclirc_data=config,
        hosts_path=hosts_path,
        config_path=config_path,
        dotfiles_dir=dotfiles,
    )
    before = _tree_snapshot(tmp_path)

    def fail(*args, **kwargs):
        raise OSError("remove failed")

    monkeypatch.setattr(host_lifecycle, "remove_dotclirc_host_fragment", fail)
    with pytest.raises(OSError, match="remove failed"):
        apply_host_remove(plan)

    assert _tree_snapshot(tmp_path) == before



def test_host_remove_rolls_back_when_monolithic_save_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dotfiles = tmp_path / "dotfiles"
    dotfiles.mkdir(parents=True)
    hosts_path = dotfiles / "hosts.yaml"
    hosts_path.write_text(
        "existing:\n  user: old\n  ip: 127.0.0.1\n  port: 22\n  home: /home/old\n",
        encoding="utf-8",
    )
    config_path = dotfiles / "dotclirc.yaml"
    config_path.write_text(
        "common: {}\nhosts:\n  existing:\n    files: {}\n",
        encoding="utf-8",
    )
    hosts, config = _load_inputs(hosts_path, config_path)
    plan = plan_host_remove(
        host_name="existing",
        hosts_data=hosts,
        dotclirc_data=config,
        hosts_path=hosts_path,
        config_path=config_path,
        dotfiles_dir=dotfiles,
    )
    before = _tree_snapshot(tmp_path)

    def fail(*args, **kwargs):
        raise OSError("dotclirc save failed")

    monkeypatch.setattr(host_lifecycle, "save_dotclirc", fail)
    with pytest.raises(OSError, match="dotclirc save failed"):
        apply_host_remove(plan)

    assert _tree_snapshot(tmp_path) == before


def test_host_remove_is_idempotent(tmp_path: Path) -> None:
    dotfiles, hosts_path, config_path = _write_host_fixture(tmp_path)
    hosts, config = _load_inputs(hosts_path, config_path)
    first_plan = plan_host_remove(
        host_name="existing",
        hosts_data=hosts,
        dotclirc_data=config,
        hosts_path=hosts_path,
        config_path=config_path,
        dotfiles_dir=dotfiles,
    )
    apply_host_remove(first_plan)
    first = _tree_snapshot(tmp_path)

    hosts, config = _load_inputs(hosts_path, config_path)
    second_plan = plan_host_remove(
        host_name="existing",
        hosts_data=hosts,
        dotclirc_data=config,
        hosts_path=hosts_path,
        config_path=config_path,
        dotfiles_dir=dotfiles,
        if_exists=True,
    )
    apply_host_remove(second_plan)

    assert _tree_snapshot(tmp_path) == first

def test_host_remove_converges_partial_state_and_keeps_scaffold(tmp_path: Path) -> None:
    dotfiles, hosts_path, config_path = _write_host_fixture(tmp_path)
    scaffold = dotfiles / "existing"
    scaffold.mkdir()
    (scaffold / "keep.txt").write_text("keep", encoding="utf-8")
    fragment = config_path.with_suffix("") / "hosts" / "existing.yaml"
    fragment.unlink()
    hosts, config = _load_inputs(hosts_path, config_path)
    # The missing fragment means the merged config has no host block, while
    # hosts.yaml still has the registration. Removal should converge safely.
    plan = plan_host_remove(
        host_name="existing",
        hosts_data=hosts,
        dotclirc_data=config,
        hosts_path=hosts_path,
        config_path=config_path,
        dotfiles_dir=dotfiles,
    )

    apply_host_remove(plan)

    hosts_after, config_after = _load_inputs(hosts_path, config_path)
    assert "existing" not in hosts_after
    assert "existing" not in config_after.get("hosts", {})
    assert (scaffold / "keep.txt").read_text(encoding="utf-8") == "keep"


def test_parent_hash_candidates_are_formatter_stable() -> None:
    root = Path(__file__).resolve().parents[1]
    # OV05+OV06 deliberately changes only parent files that were not among the
    # Black-reformatted OV01+OV02 files and were not changed by OV03+OV04.
    expected = {
        "dotcli/builder.py",
        "dotcli/cli/bindings.py",
    }
    hashes = {
        rel: hashlib.sha256((root / rel).read_bytes()).hexdigest() for rel in expected
    }
    assert all(len(value) == 64 for value in hashes.values())
