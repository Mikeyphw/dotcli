"""Symlink planning and application services shared by CLI and future TUI."""

from __future__ import annotations

import json
import os
import stat
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from dotcli.asset_transactions import (
    FilesystemTransaction,
    ensure_transaction_directory,
    transaction_chmod,
    transaction_roots,
    verify_mutation_parent,
)
from dotcli.cancellation import checkpoint
from dotcli.config_io import dump_json
from dotcli.dotclirc_manager import load_dotclirc
from dotcli.errors import ExternalServiceError, NotFoundError, ValidationError
from dotcli.execution_progress import declare_plan, execute_unit
from dotcli.filesystem_integrity import BoundDirectory, identity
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


def executable_payload_files(source: Path) -> list[Path]:
    """Return regular files under a directory mapping that must run from PATH."""
    if source.is_file():
        return [source]
    if not source.is_dir():
        return []
    files: list[Path] = []
    for path in sorted(source.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        if path.name.startswith(".") or path.suffix.lower() in {
            ".md",
            ".markdown",
            ".txt",
        }:
            continue
        files.append(path)
    return files


def target_is_path_directory(target_path: Path) -> bool:
    return ".local" in target_path.parts and "bin" in target_path.parts


def executable_payload_problems(source: Path) -> list[str]:
    problems: list[str] = []
    for path in executable_payload_files(source):
        if source_is_probably_binary(path):
            continue
        if not source_has_shebang(path):
            problems.append(f"{path} is missing first-line shebang")
    return problems


def normalize_executable_payload(source: Path) -> list[Path]:
    """Ensure directory-mapped PATH payload children keep execute bits."""
    changed: list[Path] = []
    for path in executable_payload_files(source):
        if not os.access(path, os.X_OK):
            original_mode = path.stat().st_mode
            transaction_chmod(
                path, original_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
            )
            changed.append(path)
    return changed


def entry_for_host(entry: dict[str, Any], host_name: str) -> bool:
    only_hosts = set(entry.get("only_hosts", []) or [])
    exclude_hosts = set(
        entry.get("exclude_hosts", []) or entry.get("ignore_hosts", []) or []
    )
    if only_hosts and host_name not in only_hosts:
        return False
    return host_name not in exclude_hosts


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
    return target_is_path_directory(target_path) and (
        source.is_file() or source.is_dir()
    )


def load_tracked_records(
    tracking_base: Path, host_name: str
) -> dict[str, dict[str, str]]:
    """Load canonical managed-symlink records, accepting legacy list entries."""
    tracking_file = tracking_base / f"{host_name}_symlinks.json"
    if not tracking_file.exists():
        return {}
    try:
        with tracking_file.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, TypeError, json.JSONDecodeError):
        return {}

    if isinstance(data, dict):
        raw_records = data.get("links", [])
    elif isinstance(data, list):
        raw_records = data
    else:
        return {}

    records: dict[str, dict[str, str]] = {}
    if not isinstance(raw_records, list):
        return records
    for item in raw_records:
        if not isinstance(item, dict):
            continue
        target = item.get("target")
        source = item.get("source")
        if not isinstance(target, str) or not target:
            continue
        records[target] = {
            "target": target,
            "source": source if isinstance(source, str) else "",
            "type": str(item.get("type") or "symlink"),
        }
    return records


def load_tracked_targets(tracking_base: Path, host_name: str) -> set[str]:
    """Return tracked target paths for backward-compatible callers."""
    return set(load_tracked_records(tracking_base, host_name))


def _record_for_spec(spec: SymlinkSpec) -> dict[str, str]:
    return {
        "target": str(spec.target),
        "source": str(spec.source),
        "type": "symlink",
    }


def _target_matches_record(target: Path, record: dict[str, str]) -> bool:
    if not target.is_symlink():
        return False
    recorded_source = record.get("source", "")
    if not recorded_source:
        return False
    try:
        return target.resolve() == Path(recorded_source).resolve()
    except OSError:
        return False


def _validate_source(spec: SymlinkSpec) -> str | None:
    source = spec.source
    if not source.exists():
        return f"Missing symlink source: {source}"
    if spec.file_type == "dir" and not source.is_dir():
        return f"Expected directory symlink source: {source}"
    if spec.file_type != "dir" and source.is_dir():
        return f"Expected file symlink source: {source}"
    if spec.file_type == "dir" and target_is_path_directory(spec.target):
        problems = executable_payload_problems(source)
        if problems:
            return "Invalid executable directory payload: " + "; ".join(problems)
    return None


def _tracking_payload(host_name: str, records: list[dict[str, str]]) -> dict[str, Any]:
    return {
        "version": 2,
        "host": host_name,
        "links": sorted(records, key=lambda item: item["target"]),
    }


def _lexists(path: Path) -> bool:
    return path.exists() or path.is_symlink()


def _load_all_tracking_records(
    tracking_base: Path, active_host: str
) -> dict[str, dict[str, dict[str, str]]]:
    records: dict[str, dict[str, dict[str, str]]] = {}
    if not tracking_base.exists():
        return records
    for tracking_file in sorted(tracking_base.glob("*_symlinks.json")):
        host_name = tracking_file.name[: -len("_symlinks.json")]
        if not host_name or host_name == active_host:
            continue
        records[host_name] = load_tracked_records(tracking_base, host_name)
    return records


def _target_has_other_owner(
    target: Path,
    record: dict[str, str],
    other_records: dict[str, dict[str, dict[str, str]]],
) -> bool:
    target_key = str(target)
    expected_source = record.get("source", "")
    for host_records in other_records.values():
        other = host_records.get(target_key)
        if not other:
            continue
        if expected_source and other.get("source", "") != expected_source:
            continue
        if _target_matches_record(target, other):
            return True
    return False


def _plan_target_conflicts(plan: dict[str, list[SymlinkSpec]]) -> list[dict[str, str]]:
    owners: dict[str, list[SymlinkSpec]] = {}
    for specs in plan.values():
        for spec in specs:
            owners.setdefault(str(spec.target), []).append(spec)

    conflicts: list[dict[str, str]] = []
    for target, specs in owners.items():
        source_keys = {str(spec.source) for spec in specs}
        if len(source_keys) <= 1:
            continue
        hosts = ", ".join(sorted({spec.host for spec in specs}))
        sources = ", ".join(sorted(source_keys))
        conflicts.append(
            {
                "host": hosts,
                "source": sources,
                "target": target,
                "error": (
                    "Multiple selected symlink entries want the same target "
                    "with different sources; split the selection or fix Dotclirc ownership."
                ),
            }
        )
    return conflicts


def _symlink_transaction_paths(
    *,
    specs: list[SymlinkSpec],
    previous: dict[str, dict[str, str]],
    stale: list[str],
    tracking_base: Path,
    host_name: str,
) -> list[Path]:
    paths: list[Path] = [tracking_base / f"{host_name}_symlinks.json"]
    for spec in specs:
        paths.append(spec.target)
        if (
            spec.file_type == "file"
            and spec.executable
            and spec.source.stat().st_mode & 0o111 != 0o111
        ):
            paths.append(spec.source.resolve())
        if spec.file_type == "dir" and target_is_path_directory(spec.target):
            paths.extend(
                path
                for path in executable_payload_files(spec.source)
                if not os.access(path, os.X_OK)
            )
    for target_key in stale:
        paths.append(Path(target_key))
    return transaction_roots(paths)


def backup_existing_target(
    target_path: Path, *, transaction: FilesystemTransaction | None = None
) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    backup_path = target_path.with_name(f"{target_path.name}.backup-{timestamp}")
    counter = 1
    while _lexists(backup_path):
        backup_path = target_path.with_name(
            f"{target_path.name}.backup-{timestamp}-{counter}"
        )
        counter += 1
    if transaction is None:
        with FilesystemTransaction([target_path], move_only=[target_path]) as owned:
            owned.move_aside(target_path, backup_path)
            owned.commit()
    else:
        transaction.move_aside(target_path, backup_path)
    return backup_path


@dataclass(frozen=True)
class SymlinkIntent:
    """Configured mapping, without inspecting either filesystem endpoint."""

    host: str
    scope: str
    rel_path: str
    source: Path
    target: Path
    file_type: str
    executable: bool | None


def plan_symlink_intents(
    config: dict[str, Any],
    *,
    target_hosts: list[str],
    dotfiles_dir: Path,
    home_dir: Path,
) -> dict[str, list[SymlinkIntent]]:
    """Resolve the same declarations used by native apply, without probing."""
    plan: dict[str, list[SymlinkIntent]] = {}
    for target_host in target_hosts:
        specs: list[SymlinkIntent] = []
        host_config = config.get("hosts", {}).get(target_host, {})
        for scope, files in (
            ("common", config.get("common", {})),
            (target_host, host_config.get("files", host_config)),
        ):
            for rel_path, item in files.items():
                if not isinstance(item, dict):
                    item = {"target": item, "type": "file"}
                if not entry_for_host(item, target_host):
                    continue
                specs.append(
                    SymlinkIntent(
                        host=target_host,
                        scope=scope,
                        rel_path=str(rel_path),
                        source=dotfiles_dir / scope / rel_path,
                        target=home_dir / (item.get("target") or rel_path),
                        file_type=str(item.get("type", "file")),
                        executable=(
                            bool(item["executable"]) if "executable" in item else None
                        ),
                    )
                )
        plan[target_host] = specs
    return plan


def plan_symlinks(
    config: dict[str, Any],
    *,
    target_hosts: list[str],
    dotfiles_dir: Path,
    home_dir: Path,
) -> dict[str, list[SymlinkSpec]]:
    """Materialize configured intents using native executable inference."""
    intents = plan_symlink_intents(
        config,
        target_hosts=target_hosts,
        dotfiles_dir=dotfiles_dir,
        home_dir=home_dir,
    )
    plan = {}
    for host, rows in intents.items():
        specs = []
        for row in rows:
            entry = {} if row.executable is None else {"executable": row.executable}
            specs.append(
                SymlinkSpec(
                    host=row.host,
                    scope=row.scope,
                    rel_path=row.rel_path,
                    source=row.source,
                    target=row.target,
                    file_type=row.file_type,
                    executable=is_executable_target(entry, row.source),
                    executable_hint=show_executable_hint(row.target, entry, row.source),
                )
            )
        plan[host] = specs
    return plan


def apply_symlink_plan(
    plan: dict[str, list[SymlinkSpec]],
    *,
    tracking_base: Path,
    dry_run: bool = False,
    force: bool = False,
    verify_ownership=None,
) -> dict[str, Any]:
    """Reconcile desired symlinks against canonical ownership state.

    The planner is shared by live and dry-run paths.  Live application snapshots
    every mutated target, tracking file, source chmod candidate, and created
    parent sentinel before the first write.  A late failure therefore restores
    files, symlinks, executable bits, tracking manifests, backups, and empty
    parents to the pre-apply state.
    """
    results: dict[str, Any] = {
        "created": [],
        "skipped": [],
        "removed": [],
        "errors": [],
        "backups": [],
        "per_host": {},
        "ok": True,
    }

    if plan:
        declare_plan(("local", len(plan)))

    plan_conflicts = _plan_target_conflicts(plan)
    if plan_conflicts:
        results["errors"].extend(plan_conflicts)
        for host_name in plan:
            results["per_host"][host_name] = {
                "created": [],
                "skipped": [],
                "removed": [],
                "errors": plan_conflicts,
                "applied": False,
            }
        results["ok"] = False
        return results

    def apply_host(host_name, specs):
        previous = load_tracked_records(tracking_base, host_name)
        other_records = _load_all_tracking_records(tracking_base, host_name)
        if verify_ownership is not None:
            verify_ownership(previous, other_records)
        desired = {str(spec.target): spec for spec in specs}
        host_errors: list[dict[str, str]] = []

        for spec in specs:
            error = _validate_source(spec)
            if error:
                host_errors.append(
                    {
                        "host": host_name,
                        "source": str(spec.source),
                        "target": str(spec.target),
                        "error": error,
                    }
                )
                continue

            target_key = str(spec.target)
            if _lexists(spec.target):
                if spec.target.is_symlink():
                    try:
                        if spec.target.resolve() == spec.source.resolve():
                            continue
                    except OSError:
                        pass
                record = previous.get(target_key)
                if _target_has_other_owner(spec.target, {}, other_records):
                    host_errors.append(
                        {
                            "host": host_name,
                            "source": str(spec.source),
                            "target": target_key,
                            "error": "Other host owns destination",
                        }
                    )
                    continue
                if record and _target_matches_record(spec.target, record):
                    continue
                if not force:
                    if record:
                        message = (
                            "Refusing to replace existing target whose recorded "
                            "ownership does not match. Re-run with --force to "
                            "back it up and replace it."
                        )
                    else:
                        message = (
                            f"Refusing to replace existing unmanaged target {target_key}. "
                            "Re-run with --force to back it up and replace it."
                        )
                    host_errors.append(
                        {
                            "host": host_name,
                            "source": str(spec.source),
                            "target": target_key,
                            "error": message,
                        }
                    )

        stale = sorted(set(previous) - set(desired))
        for target_key in stale:
            target = Path(target_key)
            if not _lexists(target):
                continue
            record = previous[target_key]
            if not _target_matches_record(target, record):
                host_errors.append(
                    {
                        "host": host_name,
                        "source": record.get("source", ""),
                        "target": target_key,
                        "error": (
                            "Refusing to remove stale target because its "
                            "filesystem identity no longer matches Dotcli ownership."
                        ),
                    }
                )

        if host_errors:
            results["errors"].extend(host_errors)
            results["per_host"][host_name] = {
                "created": [],
                "skipped": [],
                "removed": [],
                "errors": host_errors,
                "applied": False,
            }
            results["ok"] = False
            return False

        if dry_run:
            for spec in specs:
                results["created"].append(
                    {
                        "host": host_name,
                        "source": str(spec.source),
                        "target": str(spec.target),
                        "dry_run": True,
                    }
                )
            for target_key in stale:
                results["removed"].append(
                    {
                        "host": host_name,
                        "target": target_key,
                        "dry_run": True,
                    }
                )
            results["per_host"][host_name] = {
                "created": [],
                "skipped": [],
                "removed": [],
                "errors": [],
                "applied": False,
            }
            return True

        global_lengths = {
            key: len(results[key])
            for key in ("created", "skipped", "removed", "backups")
        }
        host_created: list[dict[str, str]] = []
        host_skipped: list[dict[str, str]] = []
        host_removed: list[dict[str, str]] = []
        host_backups: list[dict[str, str]] = []
        desired_records: list[dict[str, str]] = []

        try:
            with FilesystemTransaction(
                _symlink_transaction_paths(
                    specs=specs,
                    previous=previous,
                    stale=stale,
                    tracking_base=tracking_base,
                    host_name=host_name,
                ),
                move_only=[spec.target for spec in specs],
            ) as transaction:
                if verify_ownership is not None:
                    verify_ownership(
                        load_tracked_records(tracking_base, host_name),
                        _load_all_tracking_records(tracking_base, host_name),
                    )
                for target_key in stale:
                    target = Path(target_key)
                    if not _lexists(target):
                        continue
                    record = previous[target_key]
                    row = {"host": host_name, "target": target_key}
                    if _target_has_other_owner(target, record, other_records):
                        row["reason"] = "released-shared-ownership"
                    else:
                        if not _target_matches_record(target, record):
                            raise ExternalServiceError(
                                f"Stale target identity changed: {target}"
                            )
                        with BoundDirectory(verify_mutation_parent(target)) as parent:
                            parent.remove(target.name)
                    host_removed.append(row)
                    results["removed"].append(row)

                for spec in specs:
                    source_str = str(spec.source)
                    target_str = str(spec.target)
                    record = previous.get(target_str)

                    # The source can disappear after preflight. Re-check
                    # immediately before every mutation so a broken link is
                    # never published.
                    error = _validate_source(spec)
                    if error:
                        raise ExternalServiceError(error)

                    matching = False
                    if spec.target.is_symlink():
                        try:
                            matching = spec.target.resolve() == spec.source.resolve()
                        except OSError:
                            pass
                    if matching:
                        if spec.file_type == "dir" and target_is_path_directory(
                            spec.target
                        ):
                            normalize_executable_payload(spec.source)
                        if spec.file_type == "file" and spec.executable:
                            mode = spec.source.stat().st_mode
                            if mode & 0o111 != 0o111:
                                transaction_chmod(spec.source.resolve(), mode | 0o111)
                        row = {
                            "host": host_name,
                            "source": source_str,
                            "target": target_str,
                            "reason": "already-linked",
                        }
                        host_skipped.append(row)
                        results["skipped"].append(row)
                        desired_records.append(_record_for_spec(spec))
                        continue

                    witness = verify_mutation_parent(spec.target)
                    witness.verify()
                    ensure_transaction_directory(spec.target.parent)
                    witness.verify()

                    if _lexists(spec.target):
                        if _target_has_other_owner(spec.target, {}, other_records):
                            raise ExternalServiceError("Other host owns destination")
                        if record and _target_matches_record(spec.target, record):
                            with BoundDirectory(witness) as parent:
                                parent.remove(spec.target.name)
                        else:
                            if not force:
                                raise ExternalServiceError(
                                    "Unmanaged target appeared during reconciliation"
                                )
                            backup_path = backup_existing_target(
                                spec.target, transaction=transaction
                            )
                            backup_row = {
                                "host": host_name,
                                "target": target_str,
                                "backup": str(backup_path),
                            }
                            host_backups.append(backup_row)
                            results["backups"].append(backup_row)

                    if spec.file_type == "dir" and target_is_path_directory(
                        spec.target
                    ):
                        normalize_executable_payload(spec.source)

                    expected_source = identity(spec.source.stat())
                    with BoundDirectory(witness) as parent:
                        parent.create_symlink(spec.target.name, spec.source)
                    if (
                        not spec.target.is_symlink()
                        or identity(spec.target.stat()) != expected_source
                        or identity(spec.source.stat()) != expected_source
                    ):
                        raise ExternalServiceError(
                            f"Published symlink destination changed: {spec.target}"
                        )
                    if spec.file_type == "file" and spec.executable:
                        original_mode = spec.source.stat().st_mode
                        if original_mode & 0o111 != 0o111:
                            transaction_chmod(
                                spec.source.resolve(),
                                original_mode
                                | stat.S_IXUSR
                                | stat.S_IXGRP
                                | stat.S_IXOTH,
                            )
                    row = {
                        "host": host_name,
                        "source": source_str,
                        "target": target_str,
                    }
                    host_created.append(row)
                    results["created"].append(row)
                    desired_records.append(_record_for_spec(spec))

                tracking_file = tracking_base / f"{host_name}_symlinks.json"
                if verify_ownership is not None:
                    verify_ownership(
                        load_tracked_records(tracking_base, host_name),
                        _load_all_tracking_records(tracking_base, host_name),
                    )
                payload = _tracking_payload(host_name, desired_records)
                from dotcli.config_io import text_matches

                if not text_matches(
                    tracking_file, json.dumps(payload, indent=2) + "\n"
                ):
                    dump_json(tracking_file, payload)
                transaction.commit()
        except (OSError, ValueError, ExternalServiceError) as exc:
            for key, length in global_lengths.items():
                del results[key][length:]
            error_row = {
                "host": host_name,
                "source": "",
                "target": "",
                "error": str(exc),
            }
            results["errors"].append(error_row)
            results["ok"] = False
            results["per_host"][host_name] = {
                "created": [],
                "skipped": [],
                "removed": [],
                "errors": [error_row],
                "applied": False,
            }
            return False

        results["per_host"][host_name] = {
            "created": host_created,
            "skipped": host_skipped,
            "removed": host_removed,
            "backups": host_backups,
            "errors": [],
            "applied": True,
        }

        return True

    for host_name, specs in plan.items():
        checkpoint()
        execute_unit(
            "local",
            lambda host_name=host_name, specs=specs: apply_host(host_name, specs),
        )

    return results
