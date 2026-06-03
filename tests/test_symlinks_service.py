
from pathlib import Path

import pytest

from dotcli.errors import NotFoundError, ValidationError
from dotcli.services.symlinks import apply_symlink_plan, plan_symlinks, resolve_target_hosts


def test_resolve_target_hosts_uses_current_host():
    config = {"hosts": {"workstation": {}, "server": {}}}
    result = resolve_target_hosts(
        config,
        host=None,
        all_hosts=False,
        hosts=None,
        current_host="workstation",
    )
    assert result == ["workstation"]


def test_resolve_target_hosts_rejects_unknown_host():
    config = {"hosts": {"workstation": {}}}
    with pytest.raises(NotFoundError):
        resolve_target_hosts(
            config,
            host="missing",
            all_hosts=False,
            hosts=None,
            current_host="workstation",
        )


def test_plan_symlinks_builds_common_and_host_entries(tmp_path):
    config = {
        "common": {"git/.gitconfig": {"target": ".gitconfig"}},
        "hosts": {
            "workstation": {
                "files": {
                    "zsh/.zshrc": {"target": ".zshrc"},
                }
            }
        },
    }

    plan = plan_symlinks(
        config,
        target_hosts=["workstation"],
        dotfiles_dir=tmp_path / "dotfiles",
        home_dir=tmp_path / "home",
    )

    assert "workstation" in plan
    specs = plan["workstation"]
    assert len(specs) == 2
    assert {spec.scope for spec in specs} == {"common", "workstation"}
    assert {spec.target.name for spec in specs} == {".gitconfig", ".zshrc"}


def test_apply_symlink_plan_creates_tracking_file(tmp_path):
    source = tmp_path / "dotfiles" / "common" / "gitconfig"
    source.parent.mkdir(parents=True)
    source.write_text("x", encoding="utf-8")

    home_dir = tmp_path / "home"
    tracking_dir = tmp_path / "tracking"
    config = {
        "common": {"gitconfig": {"target": ".gitconfig"}},
        "hosts": {"workstation": {}},
    }

    plan = plan_symlinks(config, target_hosts=["workstation"], dotfiles_dir=tmp_path / "dotfiles", home_dir=home_dir)
    result = apply_symlink_plan(plan, tracking_base=tracking_dir, dry_run=False, force=False)

    target = home_dir / ".gitconfig"
    assert target.is_symlink()
    assert len(result["created"]) == 1
    assert (tracking_dir / "workstation_symlinks.json").exists()


def test_apply_symlink_plan_refuses_unmanaged_existing_target_without_force(tmp_path):
    source = tmp_path / "dotfiles" / "common" / "gitconfig"
    source.parent.mkdir(parents=True)
    source.write_text("x", encoding="utf-8")

    home_dir = tmp_path / "home"
    target = home_dir / ".gitconfig"
    target.parent.mkdir(parents=True)
    target.write_text("existing", encoding="utf-8")

    config = {
        "common": {"gitconfig": {"target": ".gitconfig"}},
        "hosts": {"workstation": {}},
    }

    plan = plan_symlinks(config, target_hosts=["workstation"], dotfiles_dir=tmp_path / "dotfiles", home_dir=home_dir)
    result = apply_symlink_plan(plan, tracking_base=tmp_path / "tracking", dry_run=False, force=False)

    assert result["errors"]
    assert "Refusing to replace existing unmanaged target" in result["errors"][0]["error"]
