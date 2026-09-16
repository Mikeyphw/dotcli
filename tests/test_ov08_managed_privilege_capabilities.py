from __future__ import annotations

import importlib.util
import json
import os
import stat
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from ruamel.yaml import YAML

from dotcli import capabilities
from dotcli.privilege import RootAdapter, privileged_argv, shell_join, shell_quote
from dotcli.script_results import ScriptResult
from dotcli.script_runtime import ScriptRequest, run_request
from dotcli.services.symlinks import SymlinkSpec, apply_symlink_plan

ROOT = Path(__file__).resolve().parents[1]
DOTFILES = ROOT / "dotfiles"
YAML_SAFE = YAML(typ="safe")


def _yaml(path: Path):
    return YAML_SAFE.load(path.read_text())


def test_ov08_repository_hygiene_has_no_root_fdwrapper_artifact():
    assert not (ROOT / "anon_inode:[ksu_fdwrapper]").exists()


def test_ov08_secret_manifest_removes_committed_credentials():
    env = _yaml(DOTFILES / "bin/env.yaml")["env"]
    restic = env["RESTIC_PASSWORD"]
    assert "value" not in restic
    assert restic["secret_ref"] == "restic_password"

    chroot_config = json.loads((DOTFILES / "chroot-setup/config.json").read_text())
    assert "password" not in chroot_config
    assert chroot_config["password_env"] == "DOTCLI_CHROOT_PASSWORD"

    setup = (DOTFILES / "chroot-setup/setup.py").read_text()
    assert '"password": "1234"' not in setup
    assert "resolve_initial_password" in setup
    assert "root_run(chroot_cmd)" in setup
    assert "sudo chroot" not in setup


def test_ov08_missing_capabilities_are_computed_before_execution():
    entry = {"requires_commands": ["definitely_missing"], "requires_python": ["ghostpkg"]}
    missing = capabilities.missing_capabilities(
        "demo",
        entry,
        command_exists=lambda command: None,
        python_exists=lambda module: None,
    )
    assert "missing required command: definitely_missing" in missing
    assert "missing required python module: ghostpkg" in missing

    calls: list[str] = []

    class Executor:
        def preview(self, request):
            calls.append("preview")
            return ScriptResult.success(dry_run=True)

        def run(self, request):
            calls.append("run")
            return ScriptResult.success(changed=True)

    def fail_preflight(request: ScriptRequest) -> None:
        calls.append(f"preflight:{request.command_name}")
        raise RuntimeError("missing capability")

    with pytest.raises(RuntimeError, match="missing capability"):
        run_request(
            ScriptRequest.parse(["demo", "--mutate"]),
            Executor(),
            capability_preflight=fail_preflight,
        )
    assert calls == ["preflight:demo"]


def test_ov08_manifest_and_inventory_capability_authority_match_for_sshhelper():
    manifest = _yaml(DOTFILES / "bin/binaries.yaml")["binaries"]
    inventory = _yaml(DOTFILES / "bin/script-capabilities.yaml")
    sshhelper = manifest["sshhelper"]
    assert sshhelper["requires_commands"] == ["ssh", "rsync"]
    assert sshhelper["optional_commands"] == ["fzf", "ssh-copy-id"]
    assert capabilities.manifest_capability_drift(
        "sshhelper", sshhelper, inventory=inventory
    ) == []


def test_ov08_privilege_adapter_quotes_argv_and_chooses_platform_wrapper():
    assert shell_quote("a'b c") == "'a'\"'\"'b c'"
    assert shell_join(["echo", "a'b c", "$(touch nope)"]) == "echo 'a'\"'\"'b c' '$(touch nope)'"
    assert privileged_argv(
        ["mount", "--bind", "a'b", "/mnt/x"],
        adapter=RootAdapter(euid=0),
    ) == ["sh", "-c", shell_join(["mount", "--bind", "a\'b", "/mnt/x"])]
    assert RootAdapter(euid=2000, prefix="/data/data/com.termux/files/usr", su_path="/system/bin/su").argv_for("id") == [
        "/system/bin/su",
        "-c",
        "id",
    ]
    assert RootAdapter(euid=2000, prefix="/usr", sudo_path="/usr/bin/sudo").argv_for("id") == [
        "/usr/bin/sudo",
        "sh",
        "-c",
        "id",
    ]


@pytest.mark.parametrize(
    "relative",
    [
        "termux/tasker/mount.sh",
        "termux/bin/sdmount.sh",
        "termux/bin/rclone_mount.sh",
    ],
)
def test_ov08_privileged_mount_helpers_shell_quote_dynamic_paths(relative):
    text = (DOTFILES / relative).read_text()
    assert "sq(){" in text
    assert "mount --bind '$" not in text
    assert "umount '$" not in text
    assert "mkdir -p '$" not in text
    assert "rmdir '$" not in text
    subprocess.run(["bash", "-n", str(DOTFILES / relative)], check=True)


def test_ov08_tasker_run_command_preserves_normal_and_superuser_argv():
    text = (DOTFILES / "termux/tasker/run_command.sh").read_text()
    assert "tudo" not in text
    assert 'exec "${args[@]}"' in text
    assert "join_cmd" in text
    subprocess.run(["bash", "-n", str(DOTFILES / "termux/tasker/run_command.sh")], check=True)


def test_ov08_directory_bin_mapping_normalizes_child_executable_modes(tmp_path: Path):
    source = tmp_path / "dotfiles" / "host" / "bin"
    home = tmp_path / "home"
    tracking = tmp_path / "tracking"
    source.mkdir(parents=True)
    home.mkdir()
    tracking.mkdir()
    tool = source / "tool"
    tool.write_text("#!/usr/bin/env bash\necho ok\n")
    tool.chmod(0o600)

    spec = SymlinkSpec(
        host="host",
        scope="host",
        rel_path="bin",
        source=source,
        target=home / ".local" / "bin" / "specific",
        file_type="dir",
        executable=False,
        executable_hint=True,
    )
    result = apply_symlink_plan({"host": [spec]}, tracking_base=tracking)
    assert result["ok"] is True
    assert os.access(tool, os.X_OK)
    assert (home / ".local" / "bin" / "specific").is_symlink()


def test_ov08_directory_bin_mapping_rejects_missing_child_shebang(tmp_path: Path):
    source = tmp_path / "dotfiles" / "host" / "bin"
    home = tmp_path / "home"
    tracking = tmp_path / "tracking"
    source.mkdir(parents=True)
    home.mkdir()
    tracking.mkdir()
    tool = source / "broken"
    tool.write_text("echo unsafe\n")
    tool.chmod(0o600)

    spec = SymlinkSpec(
        host="host",
        scope="host",
        rel_path="bin",
        source=source,
        target=home / ".local" / "bin" / "specific",
        file_type="dir",
        executable=False,
        executable_hint=True,
    )
    result = apply_symlink_plan({"host": [spec]}, tracking_base=tracking)
    assert result["ok"] is False
    assert "missing first-line shebang" in result["errors"][0]["error"]
    assert not os.access(tool, os.X_OK)


def test_ov08_known_interpreter_backed_scripts_have_first_line_shebangs():
    for relative in (
        "common/bin/repln",
        "common/bin/dotsync-zsh-init.zsh",
        "termux/bin/filterUrlInfo.py",
        "termux/bin/jsonManager.py",
        "termux/bin/macfinder.php",
    ):
        first = (DOTFILES / relative).read_text(errors="replace").splitlines()[0]
        assert first.startswith("#!"), relative
