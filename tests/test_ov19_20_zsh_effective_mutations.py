from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import pytest

from dotcli import zsh
from dotcli.cli.parser import build_parser
from dotcli.config_io import dump_yaml, load_yaml
from dotcli.config_validation import validate_zsh_plugins_config
from dotcli.services import zsh as zsh_service


def _manifest(*plugins: dict, default_group: str = "core") -> dict:
    return {
        "mode": "groups",
        "default_group": default_group,
        "groups": {
            "core": {
                "enabled": True,
                "order": 10,
                "phase": "init",
                "plugins": list(plugins),
            },
            "other": {
                "enabled": True,
                "order": 20,
                "phase": "post_init",
                "plugins": [],
            },
        },
    }


def _plugin(name: str, **extra) -> dict:
    item = {"plugin": name, "enabled": True, "order": 10}
    item.update(extra)
    return item


def test_ov19_schema_rejects_non_string_group_and_duplicate_plugins(tmp_path: Path) -> None:
    path = tmp_path / "zsh_plugins.yaml"
    bad_group = _manifest(_plugin("owner/repo"))
    bad_group["groups"][1] = bad_group["groups"].pop("other")
    with pytest.raises(ValueError, match="groups key"):
        validate_zsh_plugins_config(bad_group, path)

    duplicate = _manifest(_plugin("owner/repo"))
    duplicate["groups"]["other"]["plugins"] = [_plugin("owner/repo")]
    with pytest.raises(ValueError, match="duplicate plugin"):
        validate_zsh_plugins_config(duplicate, path)


def test_ov19_plugin_effective_state_drives_resolve_rows_and_why(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest = tmp_path / "zsh_plugins.yaml"
    marker = tmp_path / ".plugin-present"
    data = _manifest(
        _plugin("owner/repo", detect={"files": ["~/.plugin-present"]})
    )
    dump_yaml(manifest, data)
    monkeypatch.setattr(zsh, "zsh_plugins_file", lambda: manifest)
    monkeypatch.setattr(zsh, "_host_is_local", lambda host, hosts=None: True)
    monkeypatch.setattr(zsh, "_target_home", lambda host=None: tmp_path)

    marker.write_text("ok\n", encoding="utf-8")
    assert [row["plugin"] for row in zsh.resolve_plugins("host-a")] == ["owner/repo"]
    row = zsh.plugin_rows("host-a")[0]
    why = zsh.zinit_why("host-a", "user", "owner/repo")
    assert row["active_for_host"] is True
    assert why["active_for_host"] is True
    assert why["available"] is True

    marker.unlink()
    assert zsh.resolve_plugins("host-a") == []
    row = zsh.plugin_rows("host-a")[0]
    why = zsh.zinit_why("host-a", "user", "owner/repo")
    assert row["active_for_host"] is False
    assert row["skip_reason"] == "plugin detection failed"
    assert why["active_for_host"] is False
    assert why["skip_reason"] == "plugin detection failed"
    assert zsh.zsh_unused("host-a")[0]["reason"] == "plugin detection failed"


def test_ov19_unavailable_tool_is_not_rendered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tools = tmp_path / "tools.yaml"
    dump_yaml(
        tools,
        {
            "tools": {
                "missing-tool": {
                    "enabled": True,
                    "phase": "completion",
                    "order": 10,
                    "detect": {"command": "dotcli-command-that-does-not-exist"},
                    "init": {"mode": "raw", "raw": "echo SHOULD_NOT_RENDER"},
                }
            }
        },
    )
    monkeypatch.setattr(zsh, "_host_is_local", lambda host, hosts=None: True)
    rows = zsh.resolve_tools("host-a", path=tools)
    assert rows[0]["available"] is False
    assert rows[0]["active_for_host"] is False
    assert rows[0]["skip_reason"] == "tool detection failed"
    rendered = zsh.render_tools_init("host-a", path=tools)
    assert "SHOULD_NOT_RENDER" not in "".join(rendered.values())


def test_ov20_add_plugin_before_after_is_single_manifest_transaction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest = tmp_path / "zsh_plugins.yaml"
    dump_yaml(
        manifest,
        _manifest(_plugin("owner/first"), _plugin("owner/last", order=20)),
    )
    monkeypatch.setattr(zsh, "zsh_plugins_file", lambda: manifest)

    zsh.add_plugin("owner/middle", group="core", before="owner/last")
    names = [
        item["plugin"]
        for item in load_yaml(manifest)["groups"]["core"]["plugins"]
    ]
    assert names == ["owner/first", "owner/middle", "owner/last"]
    orders = [
        item["order"] for item in load_yaml(manifest)["groups"]["core"]["plugins"]
    ]
    assert orders == [10, 20, 30]

    zsh.add_plugin("owner/end", group="core", after="owner/last")
    names = [
        item["plugin"]
        for item in load_yaml(manifest)["groups"]["core"]["plugins"]
    ]
    assert names[-1] == "owner/end"


def test_ov20_scoped_enable_repairs_positive_and_negative_filters(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest = tmp_path / "zsh_plugins.yaml"
    dump_yaml(
        manifest,
        _manifest(
            _plugin(
                "owner/repo",
                only_hosts=["alpha"],
                exclude_hosts=["beta"],
                contexts=["dev"],
                exclude_contexts=["work"],
            )
        ),
    )
    monkeypatch.setattr(zsh, "zsh_plugins_file", lambda: manifest)

    zsh.set_plugin_enabled("owner/repo", enabled=True, host="beta")
    zsh.set_plugin_enabled("owner/repo", enabled=True, context="work")
    entry = load_yaml(manifest)["groups"]["core"]["plugins"][0]
    assert set(entry["only_hosts"]) == {"alpha", "beta"}
    assert "beta" not in entry["exclude_hosts"]
    assert set(entry["contexts"]) == {"dev", "work"}
    assert "work" not in entry["exclude_contexts"]

    zsh.set_plugin_enabled("owner/repo", enabled=False)
    assert load_yaml(manifest)["groups"]["core"]["plugins"][0]["enabled"] is False


def test_ov20_service_preserves_omitted_tool_scope(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def fake(name, enabled=None, toggle=False, host=None, context=None):
        captured.update(
            name=name,
            enabled=enabled,
            toggle=toggle,
            host=host,
            context=context,
        )
        return {"name": name}

    monkeypatch.setattr(zsh_service.legacy_zsh, "set_tool_enabled", fake)
    monkeypatch.setattr(
        zsh_service.legacy_zsh,
        "get_host",
        lambda: (_ for _ in ()).throw(AssertionError("must not resolve current host")),
    )
    zsh_service.set_tool_enabled("tool", enabled=True)
    assert captured["host"] is None
    assert captured["context"] is None


def test_ov20_default_group_survives_rename_and_remove(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest = tmp_path / "zsh_plugins.yaml"
    dump_yaml(manifest, _manifest(_plugin("owner/repo"), default_group="core"))
    monkeypatch.setattr(zsh, "zsh_plugins_file", lambda: manifest)

    zsh.rename_group("core", "base")
    assert load_yaml(manifest)["default_group"] == "base"
    result = zsh.remove_group("base")
    assert result["default_group"] == "other"
    saved = load_yaml(manifest)
    assert saved["default_group"] == "other"
    assert "base" not in saved["groups"]


def test_ov20_strict_mutation_phases_reject_typos(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest = tmp_path / "zsh_plugins.yaml"
    dump_yaml(manifest, _manifest(_plugin("owner/repo")))
    monkeypatch.setattr(zsh, "zsh_plugins_file", lambda: manifest)
    with pytest.raises(ValueError, match="must be one of"):
        zsh.set_plugin_phase("owner/repo", "post-int")
    with pytest.raises(ValueError, match="must be one of"):
        zsh.add_group("new", phase="wrong")
    with pytest.raises(ValueError, match="must be one of"):
        zsh.add_plugin("owner/new", group="core", phase="wrong")


def test_ov20_source_move_parser_enforces_argument_invariants() -> None:
    parser = build_parser().parser
    with pytest.raises(SystemExit):
        parser.parse_args(["zsh", "sources", "move", "source"])
    with pytest.raises(SystemExit):
        parser.parse_args(
            ["zsh", "sources", "move", "source", "--before", "a", "--after", "b"]
        )
    with pytest.raises(SystemExit):
        parser.parse_args(
            [
                "zsh",
                "sources",
                "move",
                "source",
                "--before",
                "a",
                "--common",
                "--for-host",
                "host-a",
            ]
        )


def test_ov20_normalize_source_renames_rollback_on_config_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dotfiles = tmp_path / "dotfiles"
    source_dir = dotfiles / "common" / "sourcing"
    source_dir.mkdir(parents=True)
    first = source_dir / "alpha.zsh"
    second = source_dir / "beta.zsh"
    first.write_text("alpha\n", encoding="utf-8")
    second.write_text("beta\n", encoding="utf-8")
    config = {
        "common": {
            "sourcing/alpha.zsh": {"category": "sourcing", "order": 20},
            "sourcing/beta.zsh": {"category": "sourcing", "order": 30},
        },
        "hosts": {},
    }
    monkeypatch.setattr(zsh, "DOTFILES_DIR", dotfiles)
    monkeypatch.setattr(zsh, "_load_dotclirc", lambda: deepcopy(config))
    monkeypatch.setattr(zsh, "config_file", lambda: tmp_path / "Dotclirc")
    monkeypatch.setattr(zsh, "dotclirc_dir", lambda path=None: tmp_path / "Dotclirc.d")
    monkeypatch.setattr(
        zsh,
        "save_dotclirc_fragment",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("save failed")),
    )

    before = {p.name: p.read_bytes() for p in source_dir.iterdir()}
    with pytest.raises(RuntimeError, match="save failed"):
        zsh.normalize_sources(write_filename_prefixes=True)
    after = {p.name: p.read_bytes() for p in source_dir.iterdir()}
    assert after == before


def test_ov20_normalize_source_preflights_unmanaged_destination_collision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dotfiles = tmp_path / "dotfiles"
    source_dir = dotfiles / "common" / "sourcing"
    source_dir.mkdir(parents=True)
    (source_dir / "alpha.zsh").write_text("managed\n", encoding="utf-8")
    collision = source_dir / "10-alpha.zsh"
    collision.write_text("user\n", encoding="utf-8")
    config = {
        "common": {
            "sourcing/alpha.zsh": {"category": "sourcing", "order": 20},
        },
        "hosts": {},
    }
    monkeypatch.setattr(zsh, "DOTFILES_DIR", dotfiles)
    monkeypatch.setattr(zsh, "_load_dotclirc", lambda: deepcopy(config))
    monkeypatch.setattr(zsh, "config_file", lambda: tmp_path / "Dotclirc")
    monkeypatch.setattr(zsh, "dotclirc_dir", lambda path=None: tmp_path / "Dotclirc.d")

    with pytest.raises(ValueError, match="overwrite existing"):
        zsh.normalize_sources(write_filename_prefixes=True)
    assert collision.read_text(encoding="utf-8") == "user\n"
    assert (source_dir / "alpha.zsh").exists()
