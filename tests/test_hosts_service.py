
from pathlib import Path

import pytest

from dotcli.errors import NotFoundError, ValidationError
from dotcli.services.hosts import load_hosts_manifest, metadata_from_values, plan_host_scaffold, register_host, remove_host


def test_load_hosts_manifest_returns_validated_mapping(tmp_path):
    hosts_path = tmp_path / "hosts.yaml"
    hosts_path.write_text(
        """
alpha:
  enabled: true
  user: mike
  ip: 1.2.3.4
  port: 22
  home: /home/mike
""".strip() + "\n",
        encoding="utf-8",
    )
    _, data = load_hosts_manifest(hosts_path)
    assert sorted(data) == ["alpha"]


def test_metadata_from_values_validates_required_fields():
    with pytest.raises(ValidationError):
        metadata_from_values(user="", ip="1.2.3.4", port=22, home="/home/x")
    with pytest.raises(ValidationError):
        metadata_from_values(user="mike", ip="", port=22, home="/home/x")
    with pytest.raises(ValidationError):
        metadata_from_values(user="mike", ip="1.2.3.4", port=0, home="/home/x")
    with pytest.raises(ValidationError):
        metadata_from_values(user="mike", ip="1.2.3.4", port=22, home="")


def test_register_and_remove_host_are_pure():
    metadata = metadata_from_values(user="mike", ip="1.2.3.4", port=22, home="/home/mike")
    updated = register_host(hosts_data={}, host_name="alpha", metadata=metadata)
    assert updated["alpha"]["user"] == "mike"

    removed = remove_host(hosts_data=updated, host_name="alpha")
    assert removed == {}


def test_register_host_requires_explicit_update_or_force():
    metadata = metadata_from_values(user="mike", ip="1.2.3.4", port=22, home="/home/mike")
    with pytest.raises(ValidationError):
        register_host(hosts_data={"alpha": metadata}, host_name="alpha", metadata=metadata)


def test_remove_host_raises_not_found():
    with pytest.raises(NotFoundError):
        remove_host(hosts_data={}, host_name="missing")


def test_plan_host_scaffold_dry_run_does_not_write(tmp_path):
    result = plan_host_scaffold("alpha", dotfiles_dir=tmp_path, dry_run=True)
    assert result["created"]
    assert not (tmp_path / "alpha").exists()


def test_plan_host_scaffold_writes_files_when_not_dry_run(tmp_path):
    result = plan_host_scaffold("alpha", dotfiles_dir=tmp_path, dry_run=False)
    assert result["created"]
    assert (tmp_path / "alpha" / "bin").exists()
    assert (tmp_path / "alpha" / "sourcing" / "20-host-shell.zsh").exists()


def test_placeholder_host_template_is_present_and_sanitized():
    repo_root = Path(__file__).resolve().parents[1]
    hosts_manifest = (repo_root / "dotfiles" / "bin" / "hosts.yaml").read_text(encoding="utf-8")
    host_fragment = (repo_root / "dotfiles" / "bin" / "dotclirc" / "hosts" / "placeholder_host.yaml").read_text(encoding="utf-8")

    assert "placeholder_host:" in hosts_manifest
    assert "placeholder_host" in host_fragment

    host_root = repo_root / "dotfiles" / "placeholder_host"
    assert (host_root / "sourcing" / "20-host-shell.zsh").exists()
    assert (host_root / "home_sourcing" / "aliases.sh").exists()
    assert (host_root / "home_sourcing" / "exports.sh").exists()
    assert (host_root / "home_sourcing" / "functions.sh").exists()
    assert (host_root / "home_sourcing" / "autostart.sh").exists()
    assert (host_root / "bin" / ".gitkeep").exists()
    assert (host_root / "completions" / ".gitkeep").exists()

    for rel_path in (
        "sourcing/20-host-shell.zsh",
        "home_sourcing/aliases.sh",
        "home_sourcing/exports.sh",
        "home_sourcing/functions.sh",
    ):
        text = (host_root / rel_path).read_text(encoding="utf-8")
        assert "mike_550XDA" not in text
        assert "/home/mike" not in text
        assert "/media/mike" not in text
        assert "Mikeyphw/MyDotFiles" not in text
