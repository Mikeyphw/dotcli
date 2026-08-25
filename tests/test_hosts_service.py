
from pathlib import Path

import pytest

from dotcli.errors import NotFoundError, ValidationError
from dotcli.services.hosts import load_hosts_manifest, metadata_from_values, plan_host_scaffold, register_host, remove_host
from dotcli.cli.interaction import default_dotclirc_host_files, ensure_dotclirc_host_block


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
    host_functions = (tmp_path / "alpha" / "home_sourcing" / "functions.sh").read_text(encoding="utf-8")
    assert "have()" not in host_functions
    assert "alias_if_have()" not in host_functions


def test_plan_host_scaffold_writes_termux_style_files_for_termux_root(tmp_path):
    result = plan_host_scaffold("termux_root", dotfiles_dir=tmp_path, dry_run=False)
    assert result["created"]
    host_root = tmp_path / "termux_root"
    assert (host_root / "bin").exists()
    assert (host_root / "completions").exists()
    assert (host_root / "tasker").exists()
    assert (host_root / "sourcing" / "15-termux-shell.zsh").exists()
    assert not (host_root / "sourcing" / "20-host-shell.zsh").exists()

    host_functions = (host_root / "home_sourcing" / "functions.sh").read_text(encoding="utf-8")
    assert "have()" in host_functions
    assert "alias_if_have()" in host_functions
    assert "pc-common" not in host_functions


def test_mike_androidos_host_files_are_present_and_chroot_configured():
    repo_root = Path(__file__).resolve().parents[1]
    hosts_manifest = (repo_root / "dotfiles" / "bin" / "hosts.yaml").read_text(encoding="utf-8")
    host_fragment = (repo_root / "dotfiles" / "bin" / "dotclirc" / "hosts" / "mike_androidos.yaml").read_text(encoding="utf-8")
    zshrc = (repo_root / "dotfiles" / "mike_androidos" / ".zshrc").read_text(encoding="utf-8")
    bootstrap = (repo_root / "dotfiles" / "mike_androidos" / "bin" / "bootstrap_mike_androidos.sh").read_text(encoding="utf-8")

    assert "mike_androidos:" in hosts_manifest
    assert "kind: chroot" in hosts_manifest
    assert "chroot_path: /data/local/tmp/chrootubuntu/home/mike" in hosts_manifest
    assert "ssh_host: u0_a382@192.168.15.27" in host_fragment
    assert "sourcing/20-host-shell.zsh" in host_fragment
    assert 'DOTCLI_CURRENT_HOST="${DOTCLI_CURRENT_HOST:-mike_androidos}"' in zshrc
    assert 'dotcli/generated/zsh/current.zsh' in zshrc
    assert "HOSTFOLDER" not in zshrc
    assert "DOTCLI_PARENT_HOST" not in zshrc
    assert 'host add "$HOST_NAME"' in bootstrap
    assert '"$DOTCLI_BIN" zsh render -H "$HOST_NAME"' in bootstrap
    assert '"$DOTCLI_BIN" zsh doctor -H "$HOST_NAME"' in bootstrap
    assert '"$DOTCLI_BIN" apply -H "$HOST_NAME" --force' in bootstrap


def test_default_dotclirc_host_files_sources_functions_before_exports_for_termux_family():
    termux_files = default_dotclirc_host_files("termux")
    termux_root_files = default_dotclirc_host_files("termux_root")

    assert termux_files["home_sourcing/functions.sh"]["order"] < termux_files["home_sourcing/exports.sh"]["order"]
    assert termux_root_files["home_sourcing/functions.sh"]["order"] < termux_root_files["home_sourcing/exports.sh"]["order"]


def test_ensure_dotclirc_host_block_rewrites_existing_host_entries_in_default_order():
    config = {
        "hosts": {
            "termux_root": {
                "files": {
                    "home_sourcing/exports.sh": {"target": ".exports", "type": "file"},
                    "home_sourcing/functions.sh": {"target": ".functions", "type": "file"},
                    "custom.sh": {"target": ".custom", "type": "file"},
                }
            }
        }
    }

    ensure_dotclirc_host_block(config, "termux_root")

    files = config["hosts"]["termux_root"]["files"]
    assert list(files)[:4] == [
        "home_sourcing/functions.sh",
        "home_sourcing/autostart.sh",
        "home_sourcing/aliases.sh",
        "home_sourcing/exports.sh",
    ]
    assert files["home_sourcing/functions.sh"]["order"] == 90
    assert files["home_sourcing/exports.sh"]["order"] == 100
    assert "custom.sh" in files


def test_mike_work_host_template_is_present_and_sanitized():
    repo_root = Path(__file__).resolve().parents[1]
    hosts_manifest = (repo_root / "dotfiles" / "bin" / "hosts.yaml").read_text(encoding="utf-8")
    aliases_manifest = (repo_root / "dotfiles" / "bin" / "aliases.yaml").read_text(encoding="utf-8")
    functions_manifest = (repo_root / "dotfiles" / "bin" / "functions.yaml").read_text(encoding="utf-8")
    common_fragment = (repo_root / "dotfiles" / "bin" / "dotclirc" / "common.yaml").read_text(encoding="utf-8")
    host_fragment = (repo_root / "dotfiles" / "bin" / "dotclirc" / "hosts" / "mike_work.yaml").read_text(encoding="utf-8")
    common_exports = (repo_root / "dotfiles" / "common" / "sourcing" / "exports.sh").read_text(encoding="utf-8")
    common_functions_stub = (repo_root / "dotfiles" / "common" / "sourcing" / "functions.sh").read_text(encoding="utf-8")
    common_aliases_stub = (repo_root / "dotfiles" / "common" / "sourcing" / "aliases.sh").read_text(encoding="utf-8")
    host_aliases = (repo_root / "dotfiles" / "mike_work" / "home_sourcing" / "aliases.sh").read_text(encoding="utf-8")
    host_functions = (repo_root / "dotfiles" / "mike_work" / "home_sourcing" / "functions.sh").read_text(encoding="utf-8")
    termux_aliases = (repo_root / "dotfiles" / "termux" / "home_sourcing" / "aliases.sh").read_text(encoding="utf-8")
    termux_functions = (repo_root / "dotfiles" / "termux" / "home_sourcing" / "functions.sh").read_text(encoding="utf-8")
    termux_root_fragment = (repo_root / "dotfiles" / "bin" / "dotclirc" / "hosts" / "termux_root.yaml").read_text(encoding="utf-8")
    legacy_aliases = (repo_root / "dotfiles" / "mike_550XDA" / "home_sourcing" / "aliases.sh").read_text(encoding="utf-8")
    legacy_functions = (repo_root / "dotfiles" / "mike_550XDA" / "home_sourcing" / "functions.sh").read_text(encoding="utf-8")

    assert "mike_work:" in hosts_manifest
    assert "termux_root:" in hosts_manifest
    assert "placeholder_host" not in hosts_manifest
    assert "pc-common__have:" in functions_manifest
    assert "pc-common__alias_if_have:" in functions_manifest
    assert "pc-common__path_prepend:" in functions_manifest
    assert "pc-common__path_append:" in functions_manifest
    assert "pc-common__wineRunnerMan:" in functions_manifest
    assert "pc-common__xcpp:" in aliases_manifest
    assert "pc-common__cb:" in aliases_manifest
    assert "termux__have:" in functions_manifest
    assert "config/dotcli:" not in common_fragment
    assert "pc-common-functions.sh" in common_exports
    assert "pc-common-functions.sh" in common_functions_stub
    assert "pc-common-functions.sh" in common_aliases_stub
    assert "pc-common-aliases.sh" in common_aliases_stub
    assert "termux_root" in termux_root_fragment
    assert "sourcing/15-termux-shell.zsh" in termux_root_fragment
    assert "sourcing/20-host-shell.zsh" not in termux_root_fragment
    assert "mike_work" in host_fragment
    assert "placeholder_host" not in host_fragment
    assert "have()" not in host_functions
    assert "alias_if_have()" not in host_functions
    assert "alias_if_have()" not in host_aliases
    assert "xcpp" not in host_aliases
    assert "cb" not in host_aliases
    assert "wineRunnerMan" not in host_aliases
    assert "have()" in termux_functions
    assert "alias_if_have()" in termux_functions
    assert "alias_if_file()" in termux_functions
    assert "alias_cd()" in termux_functions
    assert "alias_if_have()" not in termux_aliases
    assert "alias_if_file()" not in termux_aliases
    assert "alias_cd()" not in termux_aliases
    assert "have()" not in legacy_functions
    assert "alias_if_have()" not in legacy_functions
    assert "alias_if_have()" not in legacy_aliases
    assert "xcpp" not in legacy_aliases
    assert "cb" not in legacy_aliases
    assert "wineRunnerMan" not in legacy_aliases
    host_root = repo_root / "dotfiles" / "mike_work"
    assert (host_root / "sourcing" / "20-host-shell.zsh").exists()
    assert (host_root / "home_sourcing" / "aliases.sh").exists()
    assert (host_root / "home_sourcing" / "exports.sh").exists()
    assert (host_root / "home_sourcing" / "functions.sh").exists()
    assert (host_root / "home_sourcing" / "autostart.sh").exists()
    assert (host_root / "legacy" / ".zshrc").exists()
    assert (host_root / "zshrc.sh").exists()
    assert (host_root / "sourcing.sh").exists()
    assert (host_root / "yazi" / "package.toml").exists()
    for rel_path in (
        "bin/brew",
        "bin/flatpak",
        "bin/nala",
        "bin/normalizer",
        "bin/snap",
        "bin/telegram",
        "bin/telegramUpdater",
    ):
        assert not (host_root / rel_path).exists()

    for rel_path in (
        "sourcing/20-host-shell.zsh",
        "home_sourcing/aliases.sh",
        "home_sourcing/exports.sh",
        "home_sourcing/functions.sh",
    ):
        text = (host_root / rel_path).read_text(encoding="utf-8")
        assert "mike_550XDA" not in text
        assert "placeholder_host" not in text


def test_rcu_manifest_falls_back_to_system_command_when_coreutils_is_missing():
    repo_root = Path(__file__).resolve().parents[1]
    functions_manifest = (repo_root / "dotfiles" / "bin" / "functions.yaml").read_text(encoding="utf-8")

    assert 'command \\"$@\\"' in functions_manifest
    assert "echo \\\"coreutils not found\\\"" not in functions_manifest
