from pathlib import Path

import pytest

from dotcli.errors import ValidationError
from dotcli.services import dotclirc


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


def test_load_dotclirc_merges_fragments_without_cli_dependencies(tmp_path):
    config_path = tmp_path / "dotclirc.yaml"
    _write_fragments(config_path)

    data = dotclirc.load_dotclirc(config_path, legacy_paths=[])

    assert sorted(data.keys()) == ["common", "hosts"]
    assert "sourcing/exports.sh" in data["common"]
    assert "testhost" in data["hosts"]


def test_load_dotclirc_falls_back_to_legacy_file(tmp_path):
    config_path = tmp_path / "dotclirc.yaml"
    _write_legacy(config_path)

    data = dotclirc.load_dotclirc(config_path, legacy_paths=[])

    assert "sourcing/exports.sh" in data["common"]
    assert "testhost" in data["hosts"]


def test_save_dotclirc_fragment_requires_host_for_host_scope(tmp_path):
    config_path = tmp_path / "dotclirc.yaml"
    config = {"common": {}, "hosts": {"testhost": {"files": {}}}}

    with pytest.raises(ValidationError):
        dotclirc.save_dotclirc_fragment(config, "host", path=config_path)


def test_save_dotclirc_fragment_rejects_invalid_scope(tmp_path):
    config_path = tmp_path / "dotclirc.yaml"
    config = {"common": {}, "hosts": {}}

    with pytest.raises(ValidationError):
        dotclirc.save_dotclirc_fragment(config, "invalid", path=config_path)
