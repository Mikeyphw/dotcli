from __future__ import annotations

import json
from argparse import Namespace
from pathlib import Path

from rich.console import Console

from dotcli import bin_manager
from dotcli.cli.dispatch import handle_symlinks_command
from dotcli.config_io import dump_yaml
from dotcli.services import symlinks as symlink_service
from dotcli.services.symlinks import apply_symlink_plan, plan_symlinks


def _symlink_plan(tmp_path: Path, names: tuple[str, ...] = ("one",)):
    dotfiles = tmp_path / "dotfiles"
    home = tmp_path / "home"
    common = {}
    for name in names:
        source = dotfiles / "common" / name
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(name, encoding="utf-8")
        common[name] = {"target": f".{name}"}
    plan = plan_symlinks(
        {"common": common, "hosts": {"alpha": {"files": {}}}},
        target_hosts=["alpha"],
        dotfiles_dir=dotfiles,
        home_dir=home,
    )
    return dotfiles, home, plan


def test_ov11_host_specific_entries_honor_host_filters(tmp_path):
    dotfiles = tmp_path / "dotfiles"
    home = tmp_path / "home"
    config = {
        "common": {},
        "hosts": {
            "alpha": {
                "files": {
                    "keep": {"target": ".keep", "only_hosts": ["alpha"]},
                    "drop": {"target": ".drop", "exclude_hosts": ["alpha"]},
                }
            }
        },
    }

    plan = plan_symlinks(
        config,
        target_hosts=["alpha"],
        dotfiles_dir=dotfiles,
        home_dir=home,
    )

    assert [spec.rel_path for spec in plan["alpha"]] == ["keep"]


def test_ov11_idempotent_reapply_preserves_canonical_tracking(tmp_path):
    _, home, plan = _symlink_plan(tmp_path)
    tracking = tmp_path / "tracking"

    first = apply_symlink_plan(plan, tracking_base=tracking)
    tracking_file = tracking / "alpha_symlinks.json"
    first_bytes = tracking_file.read_bytes()
    second = apply_symlink_plan(plan, tracking_base=tracking)

    assert first["ok"] is True
    assert second["ok"] is True
    assert len(second["skipped"]) == 1
    assert tracking_file.read_bytes() == first_bytes
    payload = json.loads(first_bytes)
    assert payload["version"] == 2
    assert payload["links"][0]["target"] == str(home / ".one")
    assert payload["links"][0]["source"].endswith("/common/one")


def test_ov11_removed_mapping_reconciles_safe_stale_link(tmp_path):
    _, home, plan = _symlink_plan(tmp_path)
    tracking = tmp_path / "tracking"
    apply_symlink_plan(plan, tracking_base=tracking)

    target = home / ".one"
    assert target.is_symlink()

    result = apply_symlink_plan({"alpha": []}, tracking_base=tracking)

    assert result["ok"] is True
    assert not target.exists()
    assert not target.is_symlink()
    state = json.loads((tracking / "alpha_symlinks.json").read_text())
    assert state["links"] == []


def test_ov11_missing_source_is_preflight_error_without_mutation(tmp_path):
    dotfiles = tmp_path / "dotfiles"
    home = tmp_path / "home"
    tracking = tmp_path / "tracking"
    plan = plan_symlinks(
        {"common": {"missing": {"target": ".missing"}}, "hosts": {"alpha": {}}},
        target_hosts=["alpha"],
        dotfiles_dir=dotfiles,
        home_dir=home,
    )

    result = apply_symlink_plan(plan, tracking_base=tracking)

    assert result["ok"] is False
    assert "Missing symlink source" in result["errors"][0]["error"]
    assert not (home / ".missing").is_symlink()
    assert not (tracking / "alpha_symlinks.json").exists()


def test_ov11_changed_user_target_is_not_deleted_from_tracking_alone(tmp_path):
    _, home, plan = _symlink_plan(tmp_path)
    tracking = tmp_path / "tracking"
    apply_symlink_plan(plan, tracking_base=tracking)
    tracking_file = tracking / "alpha_symlinks.json"
    before = tracking_file.read_bytes()

    target = home / ".one"
    target.unlink()
    target.write_text("user data", encoding="utf-8")

    result = apply_symlink_plan(plan, tracking_base=tracking)

    assert result["ok"] is False
    assert target.read_text(encoding="utf-8") == "user data"
    assert tracking_file.read_bytes() == before


def test_ov11_partial_apply_rolls_back_and_suppresses_state(tmp_path, monkeypatch):
    _, home, plan = _symlink_plan(tmp_path, ("one", "two"))
    tracking = tmp_path / "tracking"
    from dotcli.filesystem_integrity import BoundDirectory

    original = BoundDirectory.create_symlink

    def fail_second(self, name, target):
        if name == ".two":
            raise OSError("injected second target failure")
        return original(self, name, target)

    monkeypatch.setattr(BoundDirectory, "create_symlink", fail_second)
    result = apply_symlink_plan(plan, tracking_base=tracking)

    assert result["ok"] is False
    assert result["created"] == []
    assert not (home / ".one").is_symlink()
    assert not (home / ".two").is_symlink()
    assert not (tracking / "alpha_symlinks.json").exists()


def test_ov11_tracking_write_failure_rolls_back_links(tmp_path, monkeypatch):
    _, home, plan = _symlink_plan(tmp_path)
    tracking = tmp_path / "tracking"

    monkeypatch.setattr(
        symlink_service,
        "dump_json",
        lambda *args, **kwargs: (_ for _ in ()).throw(OSError("state write failed")),
    )
    result = apply_symlink_plan(plan, tracking_base=tracking)

    assert result["ok"] is False
    assert result["created"] == []
    assert not (home / ".one").is_symlink()
    assert not (tracking / "alpha_symlinks.json").exists()


def test_ov11_cli_returns_nonzero_for_reconciliation_errors(monkeypatch):
    summary = {
        "summary": "1 host(s), 1 planned symlink(s)",
        "selected_hosts": ["alpha"],
        "current_host": "alpha",
    }
    mutation = {
        "created": 0,
        "skipped": 0,
        "removed": 0,
        "errors": 1,
        "ok": False,
        "dry_run": False,
        "error_messages": ["boom"],
    }
    monkeypatch.setattr(
        "dotcli.cli.dispatch.plan_cli_symlinks",
        lambda **kwargs: (summary, {"alpha": [object()]}),
    )
    monkeypatch.setattr(
        "dotcli.cli.dispatch.apply_cli_symlink_plan",
        lambda plan, **kwargs: mutation,
    )
    monkeypatch.setattr(
        "dotcli.cli.dispatch.render_cli_symlink_result",
        lambda *args, **kwargs: None,
    )

    code = handle_symlinks_command(
        Namespace(
            symlinks_command="create",
            host=None,
            all=False,
            dry_run=False,
            force=False,
            quiet=False,
        ),
        console=Console(record=True),
        parser=type("Parser", (), {"print_help": lambda self: None})(),
    )

    assert code == 5


def _patch_binary_paths(monkeypatch, tmp_path: Path):
    dotfiles = tmp_path / "dotfiles"
    (dotfiles / "common" / "bin").mkdir(parents=True)
    (dotfiles / "common" / "completions").mkdir(parents=True)
    manifest = dotfiles / "bin" / "binaries.yaml"
    completions = dotfiles / "bin" / "completions.yaml"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text("binaries: {}\n", encoding="utf-8")
    completions.write_text("completions: {}\n", encoding="utf-8")
    monkeypatch.setattr(bin_manager, "DOTFILES_DIR", dotfiles)
    monkeypatch.setattr(bin_manager, "DOTCLI_DIR", tmp_path)
    monkeypatch.setattr(bin_manager, "binaries_file", lambda: manifest)
    return dotfiles, manifest


def _write_manifest(manifest: Path, entries: dict):
    dump_yaml(manifest, {"binaries": entries})


def test_ov12_unrelated_host_providers_do_not_shadow(tmp_path, monkeypatch):
    dotfiles, manifest = _patch_binary_paths(monkeypatch, tmp_path)
    for host in ("alpha", "beta"):
        path = dotfiles / host / "bin" / "tool"
        path.parent.mkdir(parents=True)
        path.write_text(host, encoding="utf-8")
    _write_manifest(
        manifest,
        {
            "alpha_tool": {
                "asset_kind": "binary",
                "enabled": True,
                "scope": "host",
                "host": "alpha",
                "source_path": "alpha/bin/tool",
                "target_name": "tool",
            },
            "beta_tool": {
                "asset_kind": "binary",
                "enabled": True,
                "scope": "host",
                "host": "beta",
                "source_path": "beta/bin/tool",
                "target_name": "tool",
            },
        },
    )

    assert bin_manager.inventory_rows(kind="shadow-map") == []


def test_ov12_common_and_host_unmanaged_collision_is_reported(tmp_path, monkeypatch):
    dotfiles, _ = _patch_binary_paths(monkeypatch, tmp_path)
    common = dotfiles / "common" / "bin" / "tool"
    host = dotfiles / "alpha" / "bin" / "tool"
    host.parent.mkdir(parents=True)
    common.write_text("common", encoding="utf-8")
    host.write_text("host", encoding="utf-8")

    shadows = bin_manager.inventory_rows(kind="shadow-map")

    assert len(shadows) == 1
    assert shadows[0]["name"] == "tool"
    assert shadows[0]["host"] == "alpha"
    assert all(label.startswith("unmanaged:") for label in shadows[0]["providers"])


def test_ov12_mixed_managed_unmanaged_collision_is_reported(tmp_path, monkeypatch):
    dotfiles, manifest = _patch_binary_paths(monkeypatch, tmp_path)
    common = dotfiles / "common" / "bin" / "tool"
    common.write_text("managed", encoding="utf-8")
    host = dotfiles / "alpha" / "bin" / "tool"
    host.parent.mkdir(parents=True)
    host.write_text("unmanaged", encoding="utf-8")
    _write_manifest(
        manifest,
        {
            "tool_manifest": {
                "asset_kind": "binary",
                "enabled": True,
                "scope": "common",
                "source_path": "common/bin/tool",
                "target_name": "tool",
            }
        },
    )

    shadow = bin_manager.inventory_rows(kind="shadow-map")[0]

    assert shadow["host"] == "alpha"
    assert {label.split(":", 1)[0] for label in shadow["providers"]} == {
        "managed",
        "unmanaged",
    }


def test_ov12_nested_unmanaged_binary_is_visible_with_relative_name(
    tmp_path, monkeypatch
):
    dotfiles, _ = _patch_binary_paths(monkeypatch, tmp_path)
    nested = dotfiles / "common" / "bin" / "tools" / "helper"
    nested.parent.mkdir(parents=True)
    nested.write_text("#!/bin/sh\n", encoding="utf-8")

    rows = bin_manager.inventory_rows(kind="unmanaged")

    assert any(
        row["kind"] == "unmanaged-binary"
        and row["name"] == "tools/helper"
        and row["path"] == nested
        for row in rows
    )
