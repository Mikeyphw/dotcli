from __future__ import annotations

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
DOTFILES = REPO_ROOT / "dotfiles"


def _load_yaml(relative: str) -> dict:
    return yaml.safe_load((DOTFILES / relative).read_text(encoding="utf-8"))


def _enabled_script_entries() -> dict[str, dict]:
    binaries = _load_yaml("bin/binaries.yaml")["binaries"]
    entries: dict[str, dict] = {}
    for name, entry in binaries.items():
        if not isinstance(entry, dict):
            continue
        if not entry.get("enabled", True):
            continue
        if (
            entry.get("asset_kind", "binary") != "binary"
            or entry.get("kind") != "script"
        ):
            continue
        source = DOTFILES / str(entry.get("source_path", ""))
        # Cleanup-friendly: removing a script and its config removes it from this
        # set naturally. If a local cleanup temporarily leaves a stale config row,
        # this completion test does not become the source-existence validator.
        if not source.exists():
            continue
        entries[name] = entry
    return entries


def test_every_present_enabled_managed_script_has_fzf_completion_asset() -> None:
    scripts = _enabled_script_entries()
    completions = _load_yaml("bin/completions.yaml")["completions"]
    missing: list[str] = []

    for binary_name, binary in sorted(scripts.items()):
        completion_name = str(binary.get("completion_name", "") or binary_name)
        completion = completions.get(completion_name)
        if not completion:
            missing.append(f"{binary_name}: missing completion entry {completion_name}")
            continue
        if not completion.get("enabled", True):
            missing.append(f"{binary_name}: completion {completion_name} is disabled")
            continue
        source_path = completion.get("source_path")
        completion_file = DOTFILES / str(source_path or "")
        if not source_path or not completion_file.exists():
            missing.append(
                f"{binary_name}: completion {completion_name} missing source file"
            )
            continue
        if completion_file.suffix in {".py", ".sh"}:
            missing.append(
                f"{binary_name}: completion asset {source_path} looks like an "
                "executable script and will be scanned by Python/Bash formatters"
            )
            continue
        text = completion_file.read_text(encoding="utf-8", errors="ignore")
        if "fzf" not in text or "compadd" not in text:
            missing.append(
                f"{binary_name}: completion {source_path} has no fzf path support"
            )
            continue
        if completion.get("binary") not in {None, "", binary_name}:
            missing.append(
                f"{binary_name}: completion {completion_name} belongs to "
                f"{completion.get('binary')}"
            )
            continue
        if completion.get("scope") != binary.get("scope"):
            missing.append(f"{binary_name}: completion scope mismatch")
            continue
        if binary.get("scope") == "host" and completion.get("host") != binary.get(
            "host"
        ):
            missing.append(f"{binary_name}: completion host mismatch")

    assert not missing, "\n".join(missing)


def test_completion_coverage_is_dynamic_for_script_cleanup() -> None:
    scripts = _enabled_script_entries()
    assert scripts, "expected at least one present enabled managed script"
    # This intentionally has no hard-coded script count or fixed script-name set.
    # Future cleanup may delete scripts and their config entries without having to
    # update this test; it derives the active inventory from binaries.yaml.


def test_common_and_termux_temp_sites_try_tmpdir_before_tmp() -> None:
    checked: list[str] = []
    missing: list[str] = []
    for name, entry in sorted(_enabled_script_entries().items()):
        scope = entry.get("scope")
        host = entry.get("host")
        if scope != "common" and host != "termux":
            continue
        source = DOTFILES / str(entry.get("source_path", ""))
        text = source.read_text(encoding="utf-8", errors="ignore")
        if "/tmp" not in text:
            continue
        # /data/local/tmp is an Android/Termux shared filesystem path, not the
        # generic POSIX temp fallback this hardening targets.
        generic_tmp_text = text.replace("/data/local/tmp", "")
        if "/tmp" not in generic_tmp_text:
            continue
        checked.append(f"{name}:{source.relative_to(DOTFILES)}")
        first_tmp = generic_tmp_text.find("/tmp")
        prefix = generic_tmp_text[:first_tmp]
        if "TMPDIR" not in prefix and "tempfile.gettempdir" not in prefix:
            missing.append(
                f"{name}: {source.relative_to(DOTFILES)} reaches /tmp before TMPDIR"
            )

    assert checked, "expected at least one common/Termux generic /tmp site"
    assert not missing, "\n".join(missing)
