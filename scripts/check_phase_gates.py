#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
SERVICES_ROOT = REPO_ROOT / "dotcli" / "services"


@dataclass(frozen=True)
class GateSuite:
    description: str
    tests: list[str]


PHASE_SUITES = {
    "phase1": [
        GateSuite(
            description="CLI contract and main-path regression",
            tests=["tests/test_main.py", "tests/test_cli_contract.py"],
        ),
    ],
    "phase2": [
        GateSuite(
            description="Direct service boundary tests",
            tests=[
                "tests/test_hosts_service.py",
                "tests/test_dotclirc_service.py",
                "tests/test_dotclirc_manager.py",
                "tests/test_binaries_service.py",
                "tests/test_completions_service.py",
                "tests/test_shell_assets_service.py",
                "tests/test_symlinks_service.py",
                "tests/test_rsync_service.py",
                "tests/test_git_service.py",
                "tests/test_zsh_service.py",
            ],
        ),
    ],
    "phase3": [
        GateSuite(
            description="CLI runtime / presenter / dispatch regression",
            tests=[
                "tests/test_main.py",
                "tests/test_cli_contract.py",
                "tests/test_cli_presenters.py",
                "tests/test_cli_runtime.py",
                "tests/test_cli_parser.py",
                "tests/test_cli_entrypoint.py",
            ],
        ),
    ],
    "phase4": [
        GateSuite(
            description="Web UI routes, state, and dispatch regression",
            tests=[
                "tests/test_web_cli.py",
                "tests/test_web_state.py",
                "tests/test_web_phase3.py",
                "tests/test_web_phase4.py",
            ],
        ),
    ],
    "phase5": [
        GateSuite(
            description="Legacy cleanup regression",
            tests=[
                "tests/test_tui_removal.py",
                "tests/test_legacy_cleanup.py",
            ],
        ),
    ],
    "phase6": [
        GateSuite(
            description="Script domain hardening regression",
            tests=[
                "tests/test_ov31_32_filesystem_media_contracts.py",
                "tests/test_ov33_34_updater_network_contracts.py",
                "tests/test_ov35_36_lifecycle_startup_contracts.py",
                "tests/test_ov37_38_retry_wallpaper_state.py",
                "tests/test_ov39_cleanup_selection_accounting.py",
            ],
        ),
    ],
    "phase7": [
        GateSuite(
            description="Full audit release seal",
            tests=[
                "tests/test_ov40_release_seal.py",
                "tests/test_ov40_raw_audit_closure_hotfix.py",
                "tests/test_ov03_04_results_packaging.py",
                "tests/test_ov21_22_zsh_cli_completion.py",
                "tests/test_ov23_24_web_state_streaming.py",
            ],
        ),
    ],
}


FORBIDDEN_SERVICE_PATTERNS = {
    r"\bprint\s*\(": "service code must not print",
    r"\binput\s*\(": "service code must not prompt via input()",
    r"\bPrompt\b": "service code must not depend on prompt helpers",
    r"\bConfirm\b": "service code must not depend on prompt helpers",
    r"\bquestionary\b": "service code must not import questionary",
    r"\btextual\b": "service code must not import Textual",
    r"\brich\b": "service code must not import Rich",
}


def run_pytest(paths: list[str]) -> int:
    cmd = [sys.executable, "-m", "pytest", "-q", *paths]
    env = dict(os.environ)
    env.setdefault("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    return subprocess.run(cmd, cwd=REPO_ROOT, env=env).returncode


def audit_service_layer() -> int:
    failures: list[str] = []
    for path in sorted(SERVICES_ROOT.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        for pattern, message in FORBIDDEN_SERVICE_PATTERNS.items():
            if re.search(pattern, text):
                failures.append(f"{path.relative_to(REPO_ROOT)}: {message} [{pattern}]")
    if failures:
        print("- Service-layer static audit")
        for failure in failures:
            print(f"  FAIL: {failure}")
        return 1
    print("- Service-layer static audit")
    print("  ok: no print/prompt/UI imports detected in dotcli/services/*.py")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Run refactor phase gate tests.")
    parser.add_argument("phase", choices=["phase1", "phase2", "phase3", "phase4", "phase5", "phase6", "phase7", "all"])
    args = parser.parse_args()

    phases = list(PHASE_SUITES) if args.phase == "all" else [args.phase]
    final_code = 0

    for phase in phases:
        print(f"\n== {phase} ==")
        for suite in PHASE_SUITES[phase]:
            print(f"- {suite.description}")
            print(f"  tests: {', '.join(suite.tests)}")
            code = run_pytest(suite.tests)
            final_code = final_code or code
        if phase == "phase2":
            audit_code = audit_service_layer()
            final_code = final_code or audit_code

    if final_code == 0:
        print("\nSelected phase gates passed in this environment.")
        print("This is supportive evidence, not a substitute for a broader full-suite run.")
    else:
        print("\nOne or more selected phase gates failed.")
    return final_code


if __name__ == "__main__":
    raise SystemExit(main())
