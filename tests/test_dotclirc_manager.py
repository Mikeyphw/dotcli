from pathlib import Path

import pytest

from dotcli import dotclirc_manager


def _write_legacy(path: Path) -> None:
    path.write_text(
        """
common:
  sourcing/exports.sh:
    target: .config/dotcli/env/exports.sh
    type: file
hosts:
  testhost:
    enabled: true
    files:
      sourcing/host.zsh:
        target: .config/dotcli/hosts/testhost/host.zsh
        type: file
""".strip()
        + "\n",
        encoding="utf-8",
    )


def _write_fragments(config_path: Path) -> None:
    root = config_path.with_suffix("")
    (root / "hosts").mkdir(parents=True)
    (root / "common.yaml").write_text(
        """
sourcing/exports.sh:
  target: .config/dotcli/env/exports.sh
  type: file
""".strip()
        + "\n",
        encoding="utf-8",
    )
    (root / "hosts" / "testhost.yaml").write_text(
        """
enabled: true
files:
  sourcing/host.zsh:
    target: .config/dotcli/hosts/testhost/host.zsh
    type: file
""".strip()
        + "\n",
        encoding="utf-8",
    )


def test_fragments_merge_into_legacy_shape(tmp_path):
    config_path = tmp_path / "dotclirc.yaml"
    _write_fragments(config_path)

    data = dotclirc_manager.load_dotclirc(config_path, legacy_paths=[])

    assert sorted(data.keys()) == ["common", "hosts"]
    assert "sourcing/exports.sh" in data["common"]
    assert data["hosts"]["testhost"]["enabled"] is True
    assert "sourcing/host.zsh" in data["hosts"]["testhost"]["files"]


def test_legacy_single_file_fallback(tmp_path):
    config_path = tmp_path / "dotclirc.yaml"
    _write_legacy(config_path)

    data = dotclirc_manager.load_dotclirc(config_path, legacy_paths=[])

    assert "sourcing/exports.sh" in data["common"]
    assert "testhost" in data["hosts"]


def test_fragments_take_precedence_over_legacy_file(tmp_path):
    config_path = tmp_path / "dotclirc.yaml"
    _write_legacy(config_path)
    _write_fragments(config_path)
    legacy_text = config_path.read_text(encoding="utf-8").replace("testhost", "legacyhost")
    config_path.write_text(legacy_text, encoding="utf-8")

    data = dotclirc_manager.load_dotclirc(config_path, legacy_paths=[])

    assert "testhost" in data["hosts"]
    assert "legacyhost" not in data["hosts"]


def test_invalid_host_fragment_reports_fragment_path(tmp_path):
    config_path = tmp_path / "dotclirc.yaml"
    root = config_path.with_suffix("")
    (root / "hosts").mkdir(parents=True)
    bad_path = root / "hosts" / "badhost.yaml"
    bad_path.write_text("files: []\n", encoding="utf-8")

    with pytest.raises(ValueError) as excinfo:
        dotclirc_manager.load_dotclirc(config_path, legacy_paths=[])

    assert str(bad_path) in str(excinfo.value)


def test_invalid_common_fragment_reports_fragment_path(tmp_path):
    config_path = tmp_path / "dotclirc.yaml"
    root = config_path.with_suffix("")
    root.mkdir(parents=True)
    bad_path = root / "common.yaml"
    bad_path.write_text("sourcing/bad.zsh: []\n", encoding="utf-8")

    with pytest.raises(ValueError) as excinfo:
        dotclirc_manager.load_dotclirc(config_path, legacy_paths=[])

    assert str(bad_path) in str(excinfo.value)


def test_save_common_fragment_only_updates_common(tmp_path):
    config_path = tmp_path / "dotclirc.yaml"
    _write_fragments(config_path)
    data = dotclirc_manager.load_dotclirc(config_path, legacy_paths=[])
    host_path = config_path.with_suffix("") / "hosts" / "testhost.yaml"
    host_before = host_path.read_text(encoding="utf-8")

    data["common"]["sourcing/exports.sh"]["order"] = 10
    dotclirc_manager.save_dotclirc_fragment(data, "common", path=config_path)

    assert "order: 10" in (config_path.with_suffix("") / "common.yaml").read_text(encoding="utf-8")
    assert host_path.read_text(encoding="utf-8") == host_before


def test_first_fragment_write_from_legacy_bootstraps_all_fragments(tmp_path):
    config_path = tmp_path / "dotclirc.yaml"
    _write_legacy(config_path)
    data = dotclirc_manager.load_dotclirc(config_path, legacy_paths=[])

    data["common"]["sourcing/exports.sh"]["order"] = 10
    dotclirc_manager.save_dotclirc_fragment(data, "common", path=config_path)

    assert (config_path.with_suffix("") / "common.yaml").exists()
    assert (config_path.with_suffix("") / "hosts" / "testhost.yaml").exists()


def test_save_host_fragment_only_updates_that_host(tmp_path):
    config_path = tmp_path / "dotclirc.yaml"
    _write_fragments(config_path)
    data = dotclirc_manager.load_dotclirc(config_path, legacy_paths=[])
    common_path = config_path.with_suffix("") / "common.yaml"
    common_before = common_path.read_text(encoding="utf-8")

    data["hosts"]["testhost"]["files"]["sourcing/host.zsh"]["order"] = 20
    dotclirc_manager.save_dotclirc_fragment(data, "host", "testhost", config_path)

    assert "order: 20" in (config_path.with_suffix("") / "hosts" / "testhost.yaml").read_text(encoding="utf-8")
    assert common_path.read_text(encoding="utf-8") == common_before


def test_split_dotclirc_writes_fragments_and_removes_legacy(tmp_path):
    config_path = tmp_path / "dotclirc.yaml"
    _write_legacy(config_path)

    result = dotclirc_manager.split_dotclirc(path=config_path, legacy_paths=[])

    assert not config_path.exists()
    assert (config_path.with_suffix("") / "common.yaml").exists()
    assert (config_path.with_suffix("") / "hosts" / "testhost.yaml").exists()
    assert result["host_count"] == 1
    assert dotclirc_manager.load_dotclirc(config_path, legacy_paths=[]) == result["config"]


def test_split_dotclirc_rejects_existing_fragments_without_force(tmp_path):
    config_path = tmp_path / "dotclirc.yaml"
    _write_legacy(config_path)
    first = dotclirc_manager.split_dotclirc(path=config_path, legacy_paths=[])
    second = dotclirc_manager.split_dotclirc(path=config_path, legacy_paths=[], force=True)

    assert first["config"] == second["config"]
    assert second["host_count"] == 1
