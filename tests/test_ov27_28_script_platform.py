from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

from ruamel.yaml import YAML

_YAML = YAML(typ="safe")

ROOT = Path(__file__).resolve().parents[1]
DOTFILES = ROOT / "dotfiles"

OV27_RAW = set("SBH-004 SBH-006 SBH-008 SBH-010 SBH-015 SBH-035 SBH-047 SBH-048 SBH-056 SBH-065 SBH-083 SBH-088 SBH-114 SBH-127 SBH-128 SBH-131 SBH-136 SBH-137 SBH-140 SBH-146 SBH-154 SBH-167 SBH-189 SBH-192 SBH-193 SBH-195 SBH-212 SBH-219 SBH-231 SBH-234 SBH-242 SBH-248 SBH-257 SBH-281 SBH-297".split())
OV28_RAW = set("SBH-011 SBH-023 SBH-028 SBH-029 SBH-033 SBH-057 SBH-058 SBH-060 SBH-073 SBH-080 SBH-082 SBH-084 SBH-091 SBH-099 SBH-110 SBH-112 SBH-122 SBH-147 SBH-148 SBH-198 SBH-199 SBH-205 SBH-221 SBH-223 SBH-224 SBH-244 SBH-254 SBH-272 SBH-273 SBH-275 SBH-276 SBH-277 SBH-284 SBH-291 SBH-293 SBH-294 SBH-295".split())


def manifest():
    return _YAML.load((DOTFILES / "bin/binaries.yaml").read_text())["binaries"]


def capabilities():
    return _YAML.load((DOTFILES / "bin/script-capabilities.yaml").read_text())


def test_raw_finding_coverage_is_complete():
    cov = _YAML.load((ROOT / "tests/ov27_28_coverage.yaml").read_text())
    assert set(cov["OV27"]) == OV27_RAW
    assert set(cov["OV28"]) == OV28_RAW


def test_every_enabled_manifest_source_exists_and_has_no_conflict_markers():
    missing = []
    conflicts = []
    for name, entry in manifest().items():
        if not entry.get("enabled"):
            continue
        source = DOTFILES / entry["source_path"]
        if not source.is_file():
            missing.append((name, str(source)))
            continue
        data = source.read_bytes()
        if b"<<<<<<< " in data or b">>>>>>> " in data :
            conflicts.append((name, str(source)))
    assert missing == []
    assert conflicts == []


def test_known_non_executable_or_missing_manifest_entries_are_disabled():
    m = manifest()
    for name in ("rcw", "telegram", "telegramUpdater", "p.patch", "change_uuid"):
        assert m[name]["enabled"] is False
    assert m["clearCache.py"]["source_path"] == "termux/tasker/clearCache.py"
    assert m["blackbox_clean_invalid"]["scope"] == "host"
    assert m["blackbox_clean_invalid"]["host"] == "mike_550XDA"


def test_enabled_python_third_party_imports_are_declared():
    caps = capabilities()
    package_map = caps["python_packages"]
    stdlib = set(sys.stdlib_module_names) | {"__future__"}
    unknown = []
    for name, entry in manifest().items():
        if not entry.get("enabled") or entry.get("language") != "python":
            continue
        source = DOTFILES / entry["source_path"]
        tree = ast.parse(source.read_text(errors="replace"), filename=str(source))
        roots = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                roots.add(node.module.split(".")[0])
        third_party = sorted(root for root in roots if root not in stdlib)
        for module in third_party:
            if module not in package_map:
                unknown.append((name, module))
    assert unknown == []


def test_atomic_and_concurrency_contracts_are_present():
    checks = {
        "common/bin/pack_repo": ("os.replace", "tarfile.open(temp_path, mode=\"r:gz\")"),
        "common/bin/rplc-git": ("tempfile.mkdtemp", "uuid"),
        "common/bin/apply_diff": ("_repo_identity", "apply_and_verify-locks", "uuid.uuid4"),
        "termux/bin/jsonManager.py": ("mkstemp", "os.replace"),
        "termux/bin/MergePagesUrls.py": ("mkstemp", "os.replace"),
        "termux/bin/filterUrlInfo.py": ("mkstemp", "os.replace"),
        "common/bin/zip_code": ("mkstemp", "os.replace"),
        "common/bin/encode2.py": ("encode-", "hashlib.sha256"),
        "mike_550XDA/bin/sv_watcher.py": ("lock_file_path", "hashlib.sha256"),
    }
    for rel, needles in checks.items():
        text = (DOTFILES / rel).read_text(errors="replace")
        for needle in needles:
            assert needle in text, (rel, needle)


def test_collision_guard_scripts_refuse_implicit_overwrite(tmp_path: Path):
    source = tmp_path / "a.txt"
    source.write_text("one")
    existing = tmp_path / "a.md"
    existing.write_text("keep")
    result = subprocess.run(
        [str(DOTFILES / "common/bin/chext"), "md", str(source)],
        text=True,
        capture_output=True,
    )
    assert result.returncode != 0
    assert existing.read_text() == "keep"
    assert source.read_text() == "one"


def test_send_command_missing_option_value_fails_without_hanging():
    result = subprocess.run(
        [str(DOTFILES / "common/bin/send_command"), "--ip"],
        text=True,
        capture_output=True,
        timeout=3,
    )
    assert result.returncode == 2
    assert "missing value" in result.stderr.lower()


def test_audited_portability_paths_are_removed():
    forbidden = {
        "common/bin/repo-clean": ["/bin/mv", "/bin/rm"],
        "common/bin/newScript": [".dotfiles/${HOSTNAME", "/home/mike"],
        "mike_550XDA/bin/watch_Downloads": ["myScripts", "/bin/bash $HOME"],
        "mike_550XDA/bin/aoe3_civ.sh": ["/home/mike/.local/bin/myScripts"],
        "mike_550XDA/bin/modSwitch.sh": ["/home/mike/.local/bin/myScripts"],
        "mike_550XDA/bin/update_system.sh": ["/home/mike/.local/bin/myScripts"],
        "mike_550XDA/bin/xml.sh": ["/home/mike/.local/bin/myScripts"],
        "mike_550XDA/bin/delCache": ["$MYSCRIPTS"],
        "mike_550XDA/bin/runBottle": ["bottles/Pinot"],
    }
    for rel, needles in forbidden.items():
        text = (DOTFILES / rel).read_text(errors="replace")
        for needle in needles:
            assert needle not in text, (rel, needle)


def test_termux_nvim_is_conflict_free_and_python_valid():
    p = DOTFILES / "termux/bin/nvim"
    compile(p.read_text(), str(p), "exec")
    assert "<<<<<<<" not in p.read_text()


def test_sshhelper_has_no_undeclared_paramiko_dependency():
    text = (DOTFILES / "common/bin/sshhelper").read_text()
    assert "paramiko" not in text
    compile(text, "sshhelper", "exec")


def test_move_to_symlink_requires_only_effective_transport():
    text = (DOTFILES / "common/bin/move-to-symlink").read_text()
    assert 'command_path("tar") if effective_mode == "tar"' in text
    assert 'command_path("rsync") if effective_mode == "rsync"' in text


def test_completion_contracts_match_current_commands():
    ssh = (DOTFILES / "common/completions/_sshhelper").read_text()
    assert "#compdef sshhelper" in ssh and "sshhelper.py" not in ssh
    rc = (DOTFILES / "common/completions/_rc-grab").read_text()
    assert "sed 's/:$//'" in rc
    start = (DOTFILES / "termux/completions/_startubuntu.zsh").read_text()
    assert "compdef _startsh startubuntu.zsh startubuntu" in start
    enc = (DOTFILES / "common/completions/_encode").read_text()
    assert "watch_mode" not in enc
    for option in ("--workers", "--live-stats", "--watchdog", "--verbose"):
        assert option in enc
    rscp = (DOTFILES / "common/completions/_rscp").read_text()
    assert "--exclude" in rscp
    apply = (DOTFILES / "common/completions/_apply_verify").read_text()
    assert "#compdef apply_diff" in apply
    assert "1:command:" not in apply
    assert "--restore-backup" in apply


def test_common_and_termux_audited_shebangs_are_portable():
    expected = {
        "common/bin/send_command": "#!/usr/bin/env bash",
        "common/bin/lint_runner": "#!/usr/bin/env bash",
        "common/bin/post-http": "#!/usr/bin/env zsh",
        "termux/bin/openapp": "#!/data/data/com.termux/files/usr/bin/env bash",
    }
    for rel, first in expected.items():
        assert (DOTFILES / rel).read_text().splitlines()[0] == first


def test_yazi_has_no_placeholder_or_duplicate_gvfs_bindings():
    for base in (
        DOTFILES / "common/config/yazi",
        DOTFILES / "mike_550XDA/yazi",
        DOTFILES / "mike_work/yazi",
    ):
        cfg_path = base / "yazi.toml"
        keymap_path = base / "keymap.toml"
        cfg = cfg_path.read_text(errors="replace")
        assert "YOUR_USERNAME" not in cfg
        assert "/run/user/1000" not in cfg
        parsed = tomllib.loads(cfg)
        plugin = parsed.get("plugin", {})
        assert "previewers" not in plugin
        assert "preloaders" not in plugin
        assert "prepend_previewers" in plugin
        assert "prepend_preloaders" in plugin
        keymap = tomllib.loads(keymap_path.read_text())
        bindings = [tuple(item.get("on", [])) for item in keymap.get("manager", {}).get("prepend_keymap", [])]
        assert len(bindings) == len(set(bindings)), base
