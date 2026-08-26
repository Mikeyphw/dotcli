#!/usr/bin/env python3
from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
import shutil
import subprocess
import sys

from ruamel.yaml import YAML

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CLOSURE = ROOT / "docs" / "audit-closure-map.json"
BINARIES = ROOT / "dotfiles" / "bin" / "binaries.yaml"

DIRECT_RAW_TEST = "tests/test_ov40_raw_audit_closure_hotfix.py"
DIRECT_RAW_OWNERS = {"OV25", "OV26", "OV28"}


def expected_ids(prefix: str, start: int, end: int, width: int) -> set[str]:
    return {f"{prefix}-{i:0{width}d}" for i in range(start, end + 1)}


def check_closure_map() -> list[str]:
    failures: list[str] = []
    data = json.loads(CLOSURE.read_text(encoding="utf-8"))
    consolidated = data.get("consolidated", {})
    raw = data.get("raw", {})
    expected_cf = expected_ids("CF", 1, 91, 3)
    expected_scf = expected_ids("SCF", 1, 30, 3)
    expected_bh = {f"BH-{i:02d}" if i < 100 else f"BH-{i}" for i in range(1, 163)}
    expected_sbh = expected_ids("SBH", 1, 300, 3)
    if set(consolidated) != expected_cf | expected_scf:
        failures.append("closure map does not contain exactly CF-001..091 and SCF-001..030")
    if set(raw) != expected_bh | expected_sbh:
        failures.append("closure map does not contain exactly BH-01..162 and SBH-001..300")
    if data.get("unresolved"):
        failures.append(f"closure map has unresolved findings: {data['unresolved']!r}")
    for cid, record in consolidated.items():
        owner = record.get("owner")
        tests = record.get("tests") or []
        if not owner or record.get("status") != "closed":
            failures.append(f"{cid}: missing closed owner")
        for test in tests:
            if not (ROOT / test).is_file():
                failures.append(f"{cid}: missing regression test {test}")
        for raw_id in record.get("raw", []):
            reverse = raw.get(raw_id, {})
            if reverse.get("consolidated") != cid or reverse.get("owner") != owner:
                failures.append(f"{cid}: inconsistent raw reverse mapping for {raw_id}")
    # The original foundation tests were systemic and could not prove each raw
    # script manifestation. The corrective final seal requires explicit direct
    # evidence for the owners where that gap was found during independent replay.
    direct_expected = {rid for rid, record in raw.items() if record.get("owner") in DIRECT_RAW_OWNERS}
    for rid in sorted(direct_expected):
        if DIRECT_RAW_TEST not in (raw[rid].get("tests") or []):
            failures.append(f"{rid}: missing direct raw regression evidence {DIRECT_RAW_TEST}")
    for cid, record in consolidated.items():
        if record.get("owner") in DIRECT_RAW_OWNERS and DIRECT_RAW_TEST not in (record.get("tests") or []):
            failures.append(f"{cid}: missing corrective direct regression evidence {DIRECT_RAW_TEST}")
    if not (ROOT / DIRECT_RAW_TEST).is_file():
        failures.append(f"missing direct raw regression suite: {DIRECT_RAW_TEST}")

    overlays = data.get("overlays", {})
    for n in range(1, 40):
        ov = f"OV{n:02d}"
        if ov not in overlays:
            failures.append(f"missing finding-owning overlay in closure map: {ov}")
    return failures


def enabled_manifest_entries() -> list[tuple[str, dict]]:
    yaml = YAML(typ="safe")
    data = yaml.load(BINARIES.read_text(encoding="utf-8")) or {}
    from dotcli.config_validation import validate_binaries_config
    validate_binaries_config(data, BINARIES)
    entries = data.get("binaries", {})
    return [(name, spec or {}) for name, spec in entries.items() if (spec or {}).get("enabled", True)]


def check_manifest_sources(*, strict_shell_tools: bool) -> tuple[list[str], dict[str, int]]:
    failures: list[str] = []
    counts = {"python": 0, "bash": 0, "zsh": 0, "other": 0}
    zsh = shutil.which("zsh")
    bash = shutil.which("bash")
    if strict_shell_tools and not bash:
        failures.append("bash is unavailable for final syntax validation")
    if strict_shell_tools and not zsh:
        failures.append("zsh is unavailable for final syntax validation")

    seen_common_targets: dict[str, str] = {}
    for name, spec in enabled_manifest_entries():
        source_path = spec.get("source_path")
        target = spec.get("target_name") or name
        if not isinstance(source_path, str) or not source_path:
            failures.append(f"{name}: enabled entry has no source_path")
            continue
        source = ROOT / "dotfiles" / source_path
        if not source.is_file():
            failures.append(f"{name}: missing source {source_path}")
            continue
        if spec.get("scope") == "common":
            prior = seen_common_targets.setdefault(str(target), name)
            if prior != name:
                failures.append(f"{name}: duplicate common target {target!r} also owned by {prior}")

        language = str(spec.get("language") or "unknown").lower()
        if language == "python":
            counts["python"] += 1
            try:
                ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
            except Exception as exc:
                failures.append(f"{name}: Python syntax failed: {exc}")
        elif language == "bash":
            counts["bash"] += 1
            if bash:
                proc = subprocess.run([bash, "-n", str(source)], capture_output=True, text=True)
                if proc.returncode:
                    failures.append(f"{name}: bash -n failed: {proc.stderr.strip()}")
        elif language == "zsh":
            counts["zsh"] += 1
            if zsh:
                proc = subprocess.run([zsh, "-n", str(source)], capture_output=True, text=True)
                if proc.returncode:
                    failures.append(f"{name}: zsh -n failed: {proc.stderr.strip()}")
        else:
            counts["other"] += 1
    return failures, counts


def check_packaging_contract() -> list[str]:
    failures: list[str] = []
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    setup = (ROOT / "setup.py").read_text(encoding="utf-8")
    for token in ["pytest>=8.0.0", "black>=25.0.0", "flake8>=7.0.0", "isort>=5.13.0", "httpx>=0.27.0,<1.0", "build>=1.2.0"]:
        if token not in pyproject:
            failures.append(f"pyproject dev extras missing {token}")
    if 'license = { text = "MIT" }' in pyproject:
        failures.append("pyproject still uses deprecated license table")
    if "install_requires" in setup or "extras_require" in setup or "license=" in setup:
        failures.append("setup.py duplicates canonical pyproject metadata")
    if "setup()" not in setup:
        failures.append("setup.py is not a thin compatibility shim")
    return failures


def check_phase_gate_contract() -> list[str]:
    text = (ROOT / "scripts" / "check_phase_gates.py").read_text(encoding="utf-8")
    failures = []
    for phase in ("phase6", "phase7"):
        if f'"{phase}"' not in text:
            failures.append(f"phase gate helper does not expose {phase}")
    if "test_ov40_release_seal.py" not in text:
        failures.append("phase7 does not include OV40 release-seal test")
    if "test_ov40_raw_audit_closure_hotfix.py" not in text:
        failures.append("phase7 does not include direct raw-audit closure regression test")
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate the Dotcli OV40 release seal.")
    parser.add_argument("--allow-missing-shell-tools", action="store_true", help="Permit construction hosts without zsh; final Devtool validation should omit this flag.")
    args = parser.parse_args()

    failures = []
    failures.extend(check_closure_map())
    syntax_failures, counts = check_manifest_sources(strict_shell_tools=not args.allow_missing_shell_tools)
    failures.extend(syntax_failures)
    failures.extend(check_packaging_contract())
    failures.extend(check_phase_gate_contract())

    print(f"Closure: 91 CF + 30 SCF; 162 BH + 300 SBH")
    print("Enabled manifest syntax checked:", ", ".join(f"{k}={v}" for k, v in counts.items()))
    if failures:
        for failure in failures:
            print(f"FAIL: {failure}", file=sys.stderr)
        return 1
    print("OV40 release-seal static checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
