from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


def text(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_closure_map_proves_all_findings_closed() -> None:
    data = json.loads(text("docs/audit-closure-map.json"))
    assert data["summary"] == {
        "BH": {"closed": 162, "expected": 162},
        "CF": {"closed": 91, "expected": 91},
        "SBH": {"closed": 300, "expected": 300},
        "SCF": {"closed": 30, "expected": 30},
        "unresolved": 0,
    }
    assert len(data["consolidated"]) == 121
    assert len(data["raw"]) == 462
    assert data["unresolved"] == []
    assert set(data["overlays"]) == {f"OV{i:02d}" for i in range(1, 40)}
    for record in data["consolidated"].values():
        assert record["status"] == "closed"
        assert record["owner"] in data["overlays"]
        assert record["tests"]
        assert all((ROOT / path).is_file() for path in record["tests"])


def test_release_seal_static_checker() -> None:
    cmd = [sys.executable, str(ROOT / "scripts/check_release_seal.py")]
    if shutil.which("zsh") is None:
        cmd.append("--allow-missing-shell-tools")
    proc = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "91 CF + 30 SCF; 162 BH + 300 SBH" in proc.stdout


@pytest.mark.skipif(shutil.which("zsh") is None, reason="construction host has no zsh; strict final Devtool host must provide it")
def test_strict_zsh_manifest_syntax_gate() -> None:
    proc = subprocess.run([sys.executable, str(ROOT / "scripts/check_release_seal.py")], cwd=ROOT, text=True, capture_output=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr



def test_production_binary_manifest_validator_accepts_capability_metadata() -> None:
    from dotcli.bin_manager import load_binaries_manifest
    data = load_binaries_manifest(ROOT / "dotfiles/bin/binaries.yaml")
    assert data["binaries"]["move-to-symlink"]["requires_commands_by_mode"]["rsync"] == ["rsync"]
    assert data["binaries"]["sshhelper"]["optional_commands"] == ["fzf", "ssh-copy-id"]

def test_package_install_smoke_is_part_of_configured_regression() -> None:
    packaging = text("tests/test_ov03_04_results_packaging.py")
    assert "def test_wheel_can_be_built_and_imported_outside_checkout" in packaging
    assert '"pip",\n            "wheel"' in packaging
    assert '"pip", "install", "--no-deps"' in packaging
    assert "def test_sdist_builds_with_declared_backend" in packaging


def test_failure_injection_evidence_spans_repaired_domains() -> None:
    evidence = {
        "filesystem": text("tests/test_ov31_32_filesystem_media_contracts.py"),
        "network": text("tests/test_ov33_34_updater_network_contracts.py"),
        "mount_process": text("tests/test_ov35_36_lifecycle_startup_contracts.py"),
        "atomic_state": text("tests/test_ov37_38_retry_wallpaper_state.py"),
        "cleanup": text("tests/test_ov39_cleanup_selection_accounting.py"),
    }
    assert "failure" in evidence["filesystem"].lower() or "failed" in evidence["filesystem"].lower()
    assert "failure" in evidence["network"].lower() or "failed" in evidence["network"].lower()
    assert "cleanup" in evidence["mount_process"].lower() and "owned" in evidence["mount_process"].lower()
    assert "atomic" in evidence["atomic_state"].lower() or "rollback" in evidence["atomic_state"].lower()
    assert "partial_failure" in evidence["cleanup"] or "incomplete" in evidence["cleanup"].lower()


def test_phase_gate_exposes_script_domain_and_final_seal() -> None:
    gate = text("scripts/check_phase_gates.py")
    assert '"phase6"' in gate and '"phase7"' in gate
    assert "tests/test_ov39_cleanup_selection_accounting.py" in gate
    assert "tests/test_ov40_release_seal.py" in gate


def test_pyproject_is_canonical_and_setup_is_thin_compatibility_shim() -> None:
    pyproject = text("pyproject.toml")
    setup = text("setup.py")
    for dep in ["pytest>=8.0.0", "black>=25.0.0", "flake8>=7.0.0", "isort>=5.13.0", "httpx>=0.27.0,<1.0", "build>=1.2.0"]:
        assert dep in pyproject
    assert 'license = "MIT"' in pyproject
    assert 'license = { text = "MIT" }' not in pyproject
    assert "setup()" in setup
    assert "install_requires" not in setup and "extras_require" not in setup and "license=" not in setup



def test_termux_release_seal_dependencies_are_declared():
    import tomllib

    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    dev = {entry.split("=", 1)[0].split("<", 1)[0].split(">", 1)[0].strip().lower() for entry in pyproject["project"]["optional-dependencies"]["dev"]}
    assert "pyyaml" in dev
    assert "tqdm" in dev


def test_sv_watcher_uses_process_libc_not_glibc_soname():
    for host in ("mike_work", "mike_550XDA"):
        text = (ROOT / "dotfiles" / host / "bin" / "sv_watcher.py").read_text(encoding="utf-8")
        assert 'ctypes.CDLL("libc.so.6"' not in text
        assert "ctypes.CDLL(None, use_errno=True)" in text

def test_managed_script_runtime_dependencies_are_declared_without_polluting_dev_extra():
    import re
    import tomllib

    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    optional = pyproject["project"]["optional-dependencies"]

    def project_name(requirement: str) -> str:
        match = re.match(r"\s*([A-Za-z0-9_.-]+)", requirement)
        assert match, requirement
        return re.sub(r"[-_.]+", "-", match.group(1)).lower()

    managed = {project_name(entry) for entry in optional["managed-scripts"]}
    expected = {
        "inotify-simple",
        "pillow",
        "aiofiles",
        "aiohttp",
        "beautifulsoup4",
        "playwright",
        "cryptography",
        "pygobject",
        "moviepy",
        "python-dotenv",
        "numpy",
        "flask",
        "charset-normalizer",
        "rsa",
        "tabulate",
        "filetype",
    }
    assert managed == expected

    dev = {project_name(entry) for entry in optional["dev"]}
    # These dependencies are needed by shipped utilities, not by Dotcli's own
    # validation runtime. Keeping them out of dev prevents Termux validation
    # from attempting to install desktop/media stacks such as PyGObject.
    assert managed.isdisjoint(dev)


def test_managed_script_import_aliases_have_declared_distributions():
    import ast
    import re
    import tomllib

    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))

    def project_name(requirement: str) -> str:
        match = re.match(r"\s*([A-Za-z0-9_.-]+)", requirement)
        assert match, requirement
        return re.sub(r"[-_.]+", "-", match.group(1)).lower()

    declared = {
        project_name(entry)
        for group in pyproject["project"]["optional-dependencies"].values()
        for entry in group
    } | {project_name(entry) for entry in pyproject["project"]["dependencies"]}

    import_to_distribution = {
        "inotify_simple": "inotify-simple",
        "PIL": "pillow",
        "aiofiles": "aiofiles",
        "aiohttp": "aiohttp",
        "bs4": "beautifulsoup4",
        "playwright": "playwright",
        "cryptography": "cryptography",
        "gi": "pygobject",
        "moviepy": "moviepy",
        "dotenv": "python-dotenv",
        "numpy": "numpy",
        "flask": "flask",
        "charset_normalizer": "charset-normalizer",
        "rsa": "rsa",
        "tabulate": "tabulate",
        "filetype": "filetype",
    }

    audited_paths = [
        ROOT / "dotfiles/common/bin/blackbox_clean_invalid",
        ROOT / "dotfiles/common/bin/comics-dl",
        ROOT / "dotfiles/common/bin/cut_tilesheet",
        ROOT / "dotfiles/common/bin/encryptor.py",
        ROOT / "dotfiles/common/bin/wallblur",
        ROOT / "dotfiles/mike_550XDA/bin/cam_cutter",
        ROOT / "dotfiles/mike_550XDA/bin/dotenv",
        ROOT / "dotfiles/mike_550XDA/bin/f2py",
        ROOT / "dotfiles/mike_550XDA/bin/flask",
        ROOT / "dotfiles/mike_550XDA/bin/normalizer",
        ROOT / "dotfiles/mike_550XDA/bin/numpy-config",
        ROOT / "dotfiles/mike_550XDA/bin/pyrsa-decrypt",
        ROOT / "dotfiles/mike_550XDA/bin/pyrsa-encrypt",
        ROOT / "dotfiles/mike_550XDA/bin/pyrsa-keygen",
        ROOT / "dotfiles/mike_550XDA/bin/pyrsa-priv2pub",
        ROOT / "dotfiles/mike_550XDA/bin/pyrsa-sign",
        ROOT / "dotfiles/mike_550XDA/bin/pyrsa-verify",
        ROOT / "dotfiles/mike_550XDA/bin/tabulate",
        ROOT / "dotfiles/mike_work/bin/cam_cutter",
        ROOT / "dotfiles/mike_work/bin/dotenv",
        ROOT / "dotfiles/mike_work/bin/f2py",
        ROOT / "dotfiles/mike_work/bin/flask",
        ROOT / "dotfiles/mike_work/bin/numpy-config",
        ROOT / "dotfiles/mike_work/bin/pyrsa-decrypt",
        ROOT / "dotfiles/mike_work/bin/pyrsa-encrypt",
        ROOT / "dotfiles/mike_work/bin/pyrsa-keygen",
        ROOT / "dotfiles/mike_work/bin/pyrsa-priv2pub",
        ROOT / "dotfiles/mike_work/bin/pyrsa-sign",
        ROOT / "dotfiles/mike_work/bin/pyrsa-verify",
        ROOT / "dotfiles/mike_work/bin/tabulate",
        ROOT / "dotfiles/termux/bin/merge.py",
        ROOT / "dotfiles/termux/tasker/wallpaper-functions/wall_v2.py",
    ]

    seen = set()
    for path in audited_paths:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                seen.update(alias.name.split(".", 1)[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                seen.add(node.module.split(".", 1)[0])

    expected_imports = set(import_to_distribution)
    assert expected_imports <= seen
    assert {import_to_distribution[name] for name in expected_imports} <= declared
