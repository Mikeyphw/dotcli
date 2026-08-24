"""Symlink planning and application services shared by CLI and future TUI."""

from __future__ import annotations

import json
import os
import shutil
import stat
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from dotcli.dotclirc_manager import load_dotclirc
from dotcli.errors import ExternalServiceError, NotFoundError, ValidationError
from dotcli.invariants import (
    configured_host_names,
    enabled_host_names,
    validate_host_id,
)


@dataclass(frozen=True)
class SymlinkSpec:
    """A single desired symlink mutation."""

    host: str
    scope: str
    rel_path: str
    source: Path
    target: Path
    file_type: str
    executable: bool
    executable_hint: bool


def load_symlink_config(path: Path, legacy_paths: Iterable[Path]) -> dict[str, Any]:
    """Load the dotclirc config used by the symlink domain."""
    try:
        data = load_dotclirc(path, list(legacy_paths))
    except (OSError, RuntimeError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ValidationError(str(exc)) from exc
    if not isinstance(data, dict):
        raise ValidationError(f"Invalid symlink config shape in {path}")
    return dict(data)


def resolve_target_hosts(
    config: dict[str, Any],
    *,
    host: str | None,
    all_hosts: bool,
    hosts: list[str] | None,
    current_host: str,
) -> list[str]:
    """Resolve the target host selection for symlink actions."""
    host_config = config.get("hosts", {}) or {}
    available_hosts = configured_host_names(host_config)
    enabled_hosts = enabled_host_names(host_config)
    if hosts:
        requested = [validate_host_id(name) for name in hosts]
        unknown = [name for name in requested if name not in available_hosts]
        if unknown:
            raise ValidationError(f"Unknown host(s): {', '.join(unknown)}")
        return requested
    if all_hosts:
        return enabled_hosts
    if host:
        requested = validate_host_id(host)
        if requested not in available_hosts:
            raise NotFoundError(f"Host '{requested}' not found in config")
        return [requested]
    if current_host in enabled_hosts:
        return [current_host]
    raise NotFoundError(
        f"Current host '{current_host}' not found in config. Use --for-host to choose a host or --all-hosts for all hosts."
    )


def source_has_shebang(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        with path.open("rb") as handle:
            return handle.read(2) == b"#!"
    except OSError:
        return False


def source_is_probably_binary(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        with path.open("rb") as handle:
            return b"\x00" in handle.read(4096)
    except OSError:
        return False


def entry_for_host(entry: dict[str, Any], host_name: str) -> bool:
    only_hosts = set(entry.get("only_hosts", []) or [])
    exclude_hosts = set(
        entry.get("exclude_hosts", []) or entry.get("ignore_hosts", []) or []
    )
    if only_hosts and host_name not in only_hosts:
        return False
    if host_name in exclude_hosts:
        return False
    return True


def is_executable_target(entry: dict[str, Any], source: Path) -> bool:
    if "executable" in entry:
        return bool(entry["executable"])
    return (
        source.is_file()
        and os.access(source, os.X_OK)
        and (source_has_shebang(source) or source_is_probably_binary(source))
    )


def show_executable_hint(
    target_path: Path, entry: dict[str, Any], source: Path
) -> bool:
    if bool(entry.get("executable")):
        return True
    return (
        ".local" in target_path.parts
        and "bin" in target_path.parts
        and source.is_file()
    )


def load_tracked_targets(tracking_base: Path, host_name: str) -> set[str]:
    tracking_file = tracking_base / f"{host_name}_symlinks.json"
    if not tracking_file.exists():
        return set()
    try:
        with tracking_file.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, TypeError, json.JSONDecodeError):
        return set()
    if not isinstance(data, list):
        return set()
    return {
        str(item.get("target"))
        for item in data
        if isinstance(item, dict) and isinstance(item.get("target"), str)
    }


def backup_existing_target(target_path: Path) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    backup_path = target_path.with_name(f"{target_path.name}.backup-{timestamp}")
    counter = 1
    while backup_path.exists():
        backup_path = target_path.with_name(
            f"{target_path.name}.backup-{timestamp}-{counter}"
        )
        counter += 1
    shutil.move(str(target_path), str(backup_path))
    return backup_path


def plan_symlinks(
    config: dict[str, Any],
    *,
    target_hosts: list[str],
    dotfiles_dir: Path,
    home_dir: Path,
) -> dict[str, list[SymlinkSpec]]:
    """Build a deterministic symlink plan from config."""
    plan: dict[str, list[SymlinkSpec]] = {}
    for target_host in target_hosts:
        specs: list[SymlinkSpec] = []
        common_files = config.get("common", {})
        host_config = config.get("hosts", {}).get(target_host, {})
        host_files = host_config.get("files", host_config)

        for rel_path, item in common_files.items():
            if not isinstance(item, dict):
                item = {"target": item, "type": "file"}
            if not entry_for_host(item, target_host):
                continue
            target = item.get("target")
            source = dotfiles_dir / "common" / rel_path
            target_path = home_dir / target if target else home_dir / rel_path
            specs.append(
                SymlinkSpec(
                    host=target_host,
                    scope="common",
                    rel_path=str(rel_path),
                    source=source,
                    target=target_path,
                    file_type=str(item.get("type", "file")),
                    executable=is_executable_target(item, source),
                    executable_hint=show_executable_hint(target_path, item, source),
                )
            )

        for rel_path, item in host_files.items():
            if not isinstance(item, dict):
                item = {"target": item, "type": "file"}
            target = item.get("target")
            source = dotfiles_dir / target_host / rel_path
            target_path = home_dir / target if target else home_dir / rel_path
            specs.append(
                SymlinkSpec(
                    host=target_host,
                    scope=target_host,
                    rel_path=str(rel_path),
                    source=source,
                    target=target_path,
                    file_type=str(item.get("type", "file")),
                    executable=is_executable_target(item, source),
                    executable_hint=show_executable_hint(target_path, item, source),
                )
            )

        plan[target_host] = specs
    return plan


def apply_symlink_plan(
    plan: dict[str, list[SymlinkSpec]],
    *,
    tracking_base: Path,
    dry_run: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    """Apply the symlink plan and return structured results."""
    results: dict[str, Any] = {
        "created": [],
        "skipped": [],
        "errors": [],
        "backups": [],
        "per_host": {},
    }

    for host_name, specs in plan.items():
        managed_targets = load_tracked_targets(tracking_base, host_name)
        host_created: list[dict[str, str]] = []

        for spec in specs:
            source_str = str(spec.source)
            target_str = str(spec.target)

            if dry_run:
                results["created"].append(
                    {
                        "host": host_name,
                        "source": source_str,
                        "target": target_str,
                        "dry_run": True,
                    }
                )
                continue

            try:
                spec.target.parent.mkdir(parents=True, exist_ok=True)

                if spec.target.exists() or spec.target.is_symlink():
                    if spec.target.is_symlink():
                        try:
                            if spec.target.resolve() == spec.source.resolve():
                                results["skipped"].append(
                                    {
                                        "host": host_name,
                                        "source": source_str,
                                        "target": target_str,
                                        "reason": "already-linked",
                                    }
                                )
                                continue
                        except OSError:
                            pass

                    is_managed_target = str(spec.target) in managed_targets
                    if is_managed_target:
                        if spec.target.is_dir() and not spec.target.is_symlink():
                            shutil.rmtree(spec.target)
                        else:
                            spec.target.unlink()
                    elif not force:
                        raise ExternalServiceError(
                            f"Refusing to replace existing unmanaged target {target_str}. Re-run with --force to back it up and replace it."
                        )
                    else:
                        backup_path = backup_existing_target(spec.target)
                        results["backups"].append(
                            {
                                "host": host_name,
                                "target": target_str,
                                "backup": str(backup_path),
                            }
                        )

                spec.target.symlink_to(spec.source)
                if spec.file_type == "file" and spec.executable:
                    spec.source.chmod(
                        spec.source.stat().st_mode
                        | stat.S_IXUSR
                        | stat.S_IXGRP
                        | stat.S_IXOTH
                    )
                row = {"host": host_name, "source": source_str, "target": target_str}
                host_created.append(row)
                results["created"].append(row)
            except OSError as exc:
                results["errors"].append(
                    {
                        "host": host_name,
                        "source": source_str,
                        "target": target_str,
                        "error": str(exc),
                    }
                )
            except ExternalServiceError as exc:
                results["errors"].append(
                    {
                        "host": host_name,
                        "source": source_str,
                        "target": target_str,
                        "error": str(exc),
                    }
                )

        results["per_host"][host_name] = {"created": host_created}

        if not dry_run:
            tracking_base.mkdir(parents=True, exist_ok=True)
            tracking_file = tracking_base / f"{host_name}_symlinks.json"
            with tracking_file.open("w", encoding="utf-8") as handle:
                json.dump(host_created, handle, indent=2)

    return results
