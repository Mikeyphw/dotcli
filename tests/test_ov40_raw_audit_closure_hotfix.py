from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import subprocess
import sys

import pytest
from ruamel.yaml import YAML

ROOT = Path(__file__).resolve().parents[1]
DOT = ROOT / "dotfiles"

DIRECT_RAW_IDS = frozenset("SBH-002 SBH-003 SBH-009 SBH-011 SBH-013 SBH-014 SBH-016 SBH-020 SBH-022 SBH-023 SBH-024 SBH-025 SBH-026 SBH-028 SBH-029 SBH-033 SBH-034 SBH-036 SBH-042 SBH-045 SBH-053 SBH-054 SBH-057 SBH-058 SBH-059 SBH-060 SBH-061 SBH-062 SBH-064 SBH-066 SBH-073 SBH-079 SBH-080 SBH-081 SBH-082 SBH-084 SBH-085 SBH-086 SBH-089 SBH-091 SBH-092 SBH-095 SBH-099 SBH-103 SBH-106 SBH-107 SBH-110 SBH-112 SBH-116 SBH-117 SBH-118 SBH-122 SBH-123 SBH-126 SBH-129 SBH-134 SBH-142 SBH-147 SBH-148 SBH-162 SBH-163 SBH-165 SBH-188 SBH-191 SBH-194 SBH-197 SBH-198 SBH-199 SBH-204 SBH-205 SBH-208 SBH-209 SBH-210 SBH-211 SBH-216 SBH-221 SBH-223 SBH-224 SBH-225 SBH-232 SBH-241 SBH-243 SBH-244 SBH-245 SBH-249 SBH-251 SBH-252 SBH-254 SBH-258 SBH-262 SBH-266 SBH-267 SBH-271 SBH-272 SBH-273 SBH-275 SBH-276 SBH-277 SBH-278 SBH-284 SBH-288 SBH-291 SBH-293 SBH-294 SBH-295 SBH-298 SBH-299".split())
DIRECT_RAW_OWNERS = frozenset({"OV25", "OV26", "OV28"})


def text(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8", errors="replace")


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        from importlib.machinery import SourceFileLoader
        spec = importlib.util.spec_from_loader(name, SourceFileLoader(name, str(path)))
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_ov25_phase_gate_and_interrupt_false_success_are_closed():
    phase = text("scripts/check_phase_gates.py")
    assert "audit_code = audit_service_layer()" in phase
    assert "final_code = final_code or audit_service_layer()" not in phase
    assert "ExitCode.INTERRUPTED" in text("dotfiles/common/bin/patch2git")
    assert "SystemExit(ExitCode.OK)" not in text("dotfiles/common/bin/patch2git").split("except KeyboardInterrupt:", 1)[1].split("except Exception", 1)[0]
    for host in ("mike_550XDA", "mike_work"):
        assert "sys.exit(130)" in text(f"dotfiles/{host}/bin/aoe3_civ.py")
        adb = text(f"dotfiles/{host}/bin/adb-install.sh")
        assert "status=1" in adb
        assert 'exit "$status"' in adb


def test_ov25_truthful_batch_result_contracts_are_present():
    checks = {
        "dotfiles/common/bin/ren_style": ("failures += 1", "return 1 if failures else 0"),
        "dotfiles/termux/bin/ipconfig": ("status=0", "exit \"$status\""),
        "dotfiles/termux/tasker/service-stat": ("status=0", "exit \"$status\""),
        "dotfiles/common/bin/encryptor.py": ("failures == 0", "Operation incomplete", "SystemExit(1)"),
        "dotfiles/common/bin/awesome-zsh-server": ("returncode", "send_linux_notification"),
    }
    for rel, needles in checks.items():
        source = text(rel)
        for needle in needles:
            assert needle in source, (rel, needle)
    for host in ("mike_550XDA", "mike_work"):
        for rel, needles in {
            "pkg_wrapper": ("failed=1", 'return "$failed"'),
            "update_system.py": ("return 0 if apt_result.success and flatpak_result.success else 1",),
            "bbit": ("rc1", "rc2", 'return 0 if rc1 == 0 and rc2 == 0 and total["errors"] == 0 else 1'),
            "rclone-webdav-servers.sh": ("status=0", 'exit "$status"'),
            "git_modules": ("status=0", 'exit "$status"'),
            "modSwitch.py": ("raise",),
        }.items():
            source = text(f"dotfiles/{host}/bin/{rel}")
            for needle in needles:
                assert needle in source, (host, rel, needle)


def test_ov26_clearcache_dry_run_has_no_marker_or_log_side_effect(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    mod = load_module(DOT / "termux/tasker/clearCache.py", "ov40_clearcache_dry")
    marker = tmp_path / "marker"
    log_dir = tmp_path / "logs"
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(mod, "LAST_RUN_MARKER", marker)
    monkeypatch.setattr(mod, "TERMUX_CACHE_DIRS", [home / ".cache"])
    monkeypatch.setattr(mod, "TERMUX_HOME", home)
    rc = mod.main(["--termux", "--dry-run", "--no-elevate", "--log-dir", str(log_dir), "--json"])
    assert rc == 0
    assert not marker.exists()
    assert not log_dir.exists()


def test_ov28_every_shipped_cp2rc_variant_defers_logger_until_transfer(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    original_makedirs = os.makedirs

    def deny_log_dir(path, *args, **kwargs):
        if os.fspath(path) == "/sdcard/.logs":
            raise PermissionError("synthetic unwritable log directory")
        return original_makedirs(path, *args, **kwargs)

    monkeypatch.setattr(os, "makedirs", deny_log_dir)
    variants = sorted(DOT.rglob("cp2rc"))
    assert variants, "expected at least one shipped cp2rc variant"
    for index, path in enumerate(variants):
        module = load_module(path, f"ov40_cp2rc_{index}")
        assert module.logger is None, path
        monkeypatch.setattr(sys, "argv", [str(path), "explain", "0"])
        module.main()
        assert capsys.readouterr().out.strip() == "Success"


def test_ov28_legacy_clearcache_delegates_to_canonical_implementation():
    legacy = text("dotfiles/termux/bin/clearCache.py")
    assert 'parent.parent / "tasker" / "clearCache.py"' in legacy
    manifest = YAML(typ="safe").load(text("dotfiles/bin/binaries.yaml"))
    assert manifest["binaries"]["clearCache.py"]["source_path"] == "termux/tasker/clearCache.py"


def test_ov26_cedt_dry_run_and_single_prechange_backup_contract():
    source = text("dotfiles/common/bin/cedt")
    assert 'args.dry_run and not args.replace' in source
    assert 'parser.error("--dry-run requires --replace' in source
    block = source.split('if args.replace:', 1)[1].split('edit_file(target', 1)[0]
    assert "single authoritative pre-change backup" in block
    assert "if backup is None:" in block
    # A replacement sets backup before publication; the later edit reuses it.
    assert block.index("backup = make_backup(target)") < block.index("replace_in_file")


def test_ov27_rc_fd_temp_and_partial_cache_contracts():
    source = text("dotfiles/common/bin/rc_fd")
    assert "delete=False" not in source
    assert 'os.unlink(temp_name)' in source
    assert 'raise RuntimeError(f"failed to fetch {remote}' in source
    assert 'refusing to replace the cache' in source
    assert 'os.replace(tmp_name, path)' in source


def test_ov26_git_update_preserves_path_boundaries():
    source = text("dotfiles/common/bin/git_update")
    assert "BINARIES=($(find" not in source
    assert 'find "$EXTRACT_DIR" -type f -print0' in source
    assert "read -r -d '' BIN" in source
    assert 'basename -- "$BIN"' in source


def test_ov26_cb2f_termux_clipboard_and_editor_argv_contract():
    source = text("dotfiles/common/bin/cb2f")
    assert '["termux-clipboard-get"]' in source
    assert "shlex.split" in source


def test_ov26_startubuntu_command_consumes_remaining_argv():
    source = text("dotfiles/termux/bin/startubuntu.zsh")
    command_block = source.split("--command|-c)", 1)[1].split("--debug|-d)", 1)[0]
    assert 'for local_arg in "$@"' in command_block
    assert '${(q)local_arg}' in command_block
    assert 'shift $#' in command_block
    completion = text("dotfiles/termux/completions/_startubuntu.zsh")
    assert "command argument" in completion


def test_ov26_scrcpy_reads_are_side_effect_free(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    for idx, host in enumerate(("mike_550XDA", "mike_work")):
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / f"cfg{idx}"))
        monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / f"data{idx}"))
        mod = load_module(DOT / f"{host}/bin/scrcpyw", f"ov40_scrcpy_read_{idx}")
        store = mod.ConfigStore()
        assert store.load_config() == store.default_config()
        assert store.load_state() == {}
        assert not store.config_dir.exists()
        assert not store.data_dir.exists()


def test_ov28_apt_wrapper_is_actually_installed_as_apt_and_apt_get():
    manifest = YAML(typ="safe").load(text("dotfiles/bin/binaries.yaml"))["binaries"]
    for name in ("apt", "apt-get", "apt-wrapper"):
        entry = manifest[name]
        assert entry["enabled"] is True
        assert entry["source_path"] == "mike_550XDA/bin/apt-wrapper"
        assert entry["target_name"] == name
        assert entry["host"] == "mike_550XDA"
    wrapper = text("dotfiles/mike_550XDA/bin/apt-wrapper")
    assert "apt.real" not in wrapper
    assert 'APT_ORIGINAL:-/usr/bin/apt' in wrapper
    assert 'APT_GET_ORIGINAL:-/usr/bin/apt-get' in wrapper


def test_ov26_encode_empty_directory_is_safe_and_interrupt_is_non_success(tmp_path: Path):
    source = text("dotfiles/common/bin/encode.py")
    assert "completed = []" in source
    interrupt = source.split("except KeyboardInterrupt:", 1)[1]
    assert "sys.exit(130)" in interrupt


def test_ov26_bind_mount_and_chroot_setup_quote_privileged_values():
    bind = text("dotfiles/termux/bin/bind-mount")
    assert "shell_quote" in bind
    setup = text("dotfiles/chroot-setup/setup.py")
    assert "shlex.quote(str(config[\"username\"]))" in setup
    assert "shlex.quote(chroot_script)" in setup


def test_ov40_source_audit_managed_scripts_dependencies_stay_optional():
    pyproject = text("pyproject.toml")
    assert "managed-scripts = [" in pyproject
    dev_block = pyproject.split("dev = [", 1)[1].split("]", 1)[0]
    assert "playwright" not in dev_block
    assert "PyGObject" not in dev_block
    assert "moviepy" not in dev_block


def test_ov28_termux_desktop_only_encoder_is_not_deployed():
    manifest = YAML(typ="safe").load(text("dotfiles/bin/binaries.yaml"))["binaries"]
    entry = manifest["termux__encode.py"]
    assert entry["enabled"] is False
    assert "Flatpak/GameMode" in entry["disabled_reason"]
    legacy = text("dotfiles/termux/bin/encode.py")
    assert "flatpak" in legacy and "gamemoderun" in legacy


def test_direct_raw_id_set_matches_closure_map_and_requires_direct_evidence():
    import json
    closure = json.loads(text("docs/audit-closure-map.json"))
    expected = {rid for rid, rec in closure["raw"].items() if rec["owner"] in DIRECT_RAW_OWNERS}
    assert DIRECT_RAW_IDS == expected
    direct = "tests/test_ov40_raw_audit_closure_hotfix.py"
    for rid in DIRECT_RAW_IDS:
        assert direct in closure["raw"][rid]["tests"], rid
    for cid, rec in closure["consolidated"].items():
        if rec["owner"] in DIRECT_RAW_OWNERS:
            assert direct in rec["tests"], cid


def test_ov28_all_deployed_yazi_configs_are_portable_current_and_keymaps_unique():
    import tomllib
    roots = [
        DOT / "common/config/yazi",
        DOT / "mike_550XDA/yazi",
        DOT / "mike_work/yazi",
    ]
    for base in roots:
        config = base / "yazi.toml"
        keymap = base / "keymap.toml"
        assert config.is_file(), config
        assert keymap.is_file(), keymap
        cfg_text = config.read_text(encoding="utf-8")
        assert "YOUR_USERNAME" not in cfg_text
        assert "/run/user/1000" not in cfg_text
        assert "/home/mike" not in cfg_text
        parsed = tomllib.loads(cfg_text)
        plugin = parsed.get("plugin", {})
        assert "previewers" not in plugin
        assert "preloaders" not in plugin
        assert "prepend_previewers" in plugin
        assert "prepend_preloaders" in plugin
        key_text = keymap.read_text(encoding="utf-8")
        key_data = tomllib.loads(key_text)
        manager = key_data.get("manager", {})
        prepend = manager.get("prepend_keymap", [])
        identities = [tuple(item.get("on", [])) for item in prepend]
        assert len(identities) == len(set(identities)), base


def test_ov28_common_and_startup_assets_have_no_fixed_user_or_obsolete_layouts():
    scanned = [
        ROOT / "dotfiles/common",
        ROOT / "dotfiles/chroot",
        ROOT / "dotfiles/chroot_env",
        ROOT / "dotfiles/manjaro_chroot",
        ROOT / "dotfiles/termux",
        ROOT / "dotfiles/termux_root",
    ]
    offenders = []
    for base in scanned:
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if not path.is_file():
                continue
            try:
                source = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            if "/home/mike" in source or "YOUR_USERNAME" in source:
                offenders.append(str(path.relative_to(ROOT)))
    assert offenders == []
    assert "/home/mike/.local/bin/myScripts" not in text("dotfiles/chroot/sourcing/exports.sh")
    assert '"BleachBit Cleaning" = "bbit"' in text("dotfiles/common/config/topgrade.toml")
    assert "/home/mike/poetry" not in text("dotfiles/common/completions/_poetry")
    cb = text("dotfiles/common/completions/_cb2f")
    assert '${commands[cb2f]:-cb2f}' in cb


def test_ov28_sshhelper_capabilities_match_actual_transport_commands():
    caps = YAML(typ="safe").load(text("dotfiles/bin/script-capabilities.yaml"))["assets"]["sshhelper"]
    assert caps["commands"] == ["ssh", "rsync"]
    assert set(caps["optional_commands"]) == {"fzf", "ssh-copy-id"}
    source = text("dotfiles/common/bin/sshhelper")
    assert "rsync" in source
    assert "ssh-copy-id" in source
    assert " scp " not in source
