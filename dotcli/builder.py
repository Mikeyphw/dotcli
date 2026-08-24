#!/usr/bin/env python3
"""
Dotfile Build System

A command-line tool for managing dotfiles with host-specific configurations,
special mapping rules, and automatic sourcing.sh generation.
"""

import argparse
import fnmatch
import re
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from .paths import (
    DOTFILES_DIR,
    HOME_DIR,
    COMMON_ENV_DIR,
    COMPLETIONS_COMMON_DIR,
    COMPLETIONS_SPECIFIC_DIR,
    state_file,
    legacy_state_file,
    config_file,
    legacy_config_files,
    common_dir,
    host_dir,
    hosts_file,
    legacy_hosts_files,
    dotignore_file,
    legacy_dotignore_files,
    sourcing_dir,
    sourcing_file,
    backup_dir,
    generated_shell_dir,
    zsh_config,
)
from rich.console import Console
from typing import Dict, Any, Optional, cast
from .host_resolution import get_host as resolve_current_host, host_detection_details
from .invariants import enabled_host_names, validate_host_id
from .config_io import (
    dump_json,
    dump_yaml,
    dump_yaml_to_stream,
    load_json,
    load_validated_yaml_with_legacy_migration,
)
from .read_only_config import load_dotclirc_read_only, load_mapping_read_only
from .dotclirc_manager import dotclirc_dir, load_dotclirc, save_dotclirc
from .config_validation import (
    format_config_error,
    validate_dotclirc_config,
    validate_dotignore_config,
    validate_hosts_config,
)


def get_host():
    """Resolve the current local host."""
    return resolve_current_host()


def _legacy_stdout(message: object) -> None:
    print(message)


def _legacy_stderr(message: object) -> None:
    print(message, file=sys.stderr)


def _entry_for_host(entry: dict[str, Any], host: str) -> bool:
    only_hosts = set(entry.get("only_hosts", []) or [])
    exclude_hosts = set(
        entry.get("exclude_hosts", []) or entry.get("ignore_hosts", []) or []
    )
    if only_hosts and host not in only_hosts:
        return False
    if host in exclude_hosts:
        return False
    return True


def _normalize_home_sourcing_target(rel_path: Path) -> str:
    if len(rel_path.parts) != 2:
        raise ValueError(
            f"home_sourcing only supports direct child files automatically: {rel_path}"
        )
    name = rel_path.name
    if name.startswith("."):
        return name
    if name.endswith(".sh") or name.endswith(".zsh") or name.endswith(".bash"):
        return f".{Path(name).stem}"
    raise ValueError(
        f"home_sourcing file {rel_path} must either start with '.' or use a shell-style extension "
        "(.sh/.zsh/.bash), otherwise add an explicit target in dotclirc.yaml"
    )


def _sourcing_logical_name(rel_path: str) -> str:
    return Path(rel_path).name


def _infer_order(entry: dict[str, Any], rel_path: str) -> int:
    order = entry.get("order")
    if isinstance(order, int):
        return order
    match = re.match(r"^(\d+)[-_]", Path(rel_path).name)
    if match:
        return int(match.group(1))
    if "exports" in Path(rel_path).name:
        return 10
    return 50


def _infer_phase(rel_path: str, category: str | None = None) -> str:
    name = Path(rel_path).name
    lowered = name.lower()
    if category == "sourcing" and (
        "export" in lowered or "path" in lowered or "env" in lowered
    ):
        return "pre_zinit"
    if "completion" in lowered:
        return "post_completion"
    return "post_zinit"


def _source_has_shebang(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        with path.open("rb") as handle:
            return handle.read(2) == b"#!"
    except OSError:
        return False


def _source_is_probably_binary(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        with path.open("rb") as handle:
            chunk = handle.read(4096)
    except OSError:
        return False
    if not chunk:
        return False
    return b"\x00" in chunk


def infer_executable_from_source(path: Path) -> bool:
    return (
        path.is_file()
        and os.access(path, os.X_OK)
        and (_source_has_shebang(path) or _source_is_probably_binary(path))
    )


def _make_entry(
    target: str | None,
    file_type: str,
    category: str | None = None,
    source: Path | None = None,
    include_ignore_hosts: bool = False,
) -> dict[str, Any]:
    entry: dict[str, Any] = {"target": target, "type": file_type}
    if category:
        entry["category"] = category
    if include_ignore_hosts:
        entry["ignore_hosts"] = []
    if source is not None and infer_executable_from_source(source):
        entry["executable"] = True
    if category == "sourcing":
        entry["sourced"] = True
        if source is not None:
            entry["phase"] = _infer_phase(str(source))
    elif category == "home_sourcing" and source is not None:
        entry["phase"] = _infer_phase(str(source), category)
    return entry


def _load_hosts_config(*, read_only: bool = False) -> Dict[str, Any]:
    """Load hosts config, suppressing migration when planning read-only work."""
    try:
        if read_only:
            data = load_mapping_read_only(
                hosts_file(), legacy_hosts_files(), validate_hosts_config
            )
        else:
            data = load_validated_yaml_with_legacy_migration(
                hosts_file(), legacy_hosts_files(), validate_hosts_config
            )
    except (
        FileNotFoundError,
        RuntimeError,
        TypeError,
        ValueError,
        json.JSONDecodeError,
    ) as exc:
        raise ValueError(format_config_error(exc, hosts_file())) from exc
    return cast(Dict[str, Any], data)


def _load_ignore_config(
    dotfiles_dir: Path, *, read_only: bool = False
) -> Dict[str, Any]:
    """Load ignore config, suppressing migration during dry-run planning."""
    ignore_path = dotignore_file()
    if ignore_path.parent != dotfiles_dir:
        ignore_path = dotfiles_dir / ignore_path.name
        legacy_paths = [dotfiles_dir / path.name for path in legacy_dotignore_files()]
    else:
        legacy_paths = legacy_dotignore_files()

    try:
        if read_only:
            data = load_mapping_read_only(
                ignore_path, legacy_paths, validate_dotignore_config
            )
        else:
            data = load_validated_yaml_with_legacy_migration(
                ignore_path, legacy_paths, validate_dotignore_config
            )
    except (
        FileNotFoundError,
        RuntimeError,
        TypeError,
        ValueError,
        json.JSONDecodeError,
    ) as exc:
        raise ValueError(format_config_error(exc, ignore_path)) from exc
    return cast(Dict[str, Any], data)


def _load_dotclirc_config(*, read_only: bool = False) -> Dict[str, Any]:
    """Load Dotclirc without migration when the caller is planning only."""
    config_path = config_file()
    try:
        if read_only:
            data = load_dotclirc_read_only(config_path, legacy_config_files())
        else:
            data = load_dotclirc(config_path, legacy_config_files())
    except (
        FileNotFoundError,
        RuntimeError,
        TypeError,
        ValueError,
        json.JSONDecodeError,
    ) as exc:
        raise ValueError(format_config_error(exc, config_path)) from exc
    return cast(Dict[str, Any], data)


def get_hosts(*, read_only: bool = False):
    """Get enabled build hosts without migrating config when requested."""
    # Keep the normal call shape compatible with existing adapters/tests that
    # replace _load_hosts_config with a zero-argument callable. Only the
    # explicit planning path opts into the new keyword.
    data = _load_hosts_config(read_only=True) if read_only else _load_hosts_config()
    return enabled_host_names(data)


def _normalize_ignore_patterns(patterns: list[str]) -> list[str]:
    """Normalize and de-duplicate ignore patterns."""
    normalized: list[str] = []
    seen: set[str] = set()
    for pattern in patterns:
        if not isinstance(pattern, str):
            continue
        cleaned = pattern.replace(os.sep, "/").strip()
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        normalized.append(cleaned)
    return normalized


def _compile_ignore_patterns(patterns: list[str]) -> list[re.Pattern[str]]:
    """Compile fnmatch patterns once for repeated matching."""
    compiled: list[re.Pattern[str]] = []
    for pattern in _normalize_ignore_patterns(patterns):
        compiled.append(re.compile(fnmatch.translate(pattern)))
    return compiled


def _path_and_parent_variants(rel_path: str) -> list[str]:
    variants: list[str] = []
    parts = Path(rel_path.replace(os.sep, "/")).parts
    for i in range(len(parts)):
        variants.append("/".join(parts[: i + 1]))
    return variants


def load_ignore_patterns(
    dotfiles_dir: Path, host: str, *, read_only: bool = False
) -> tuple[list[re.Pattern[str]], list[re.Pattern[str]]]:
    """Load ignore patterns from .dotignore.yaml at the root of $DOTFILES."""
    mapping_patterns: list[str] = []
    sourcing_patterns: list[str] = []

    try:
        data = _load_ignore_config(dotfiles_dir, read_only=read_only)
    except ValueError as exc:
        _legacy_stderr(f"Warning: {exc}")
        return _compile_ignore_patterns(mapping_patterns), _compile_ignore_patterns(
            sourcing_patterns
        )

    common = data.get("common", {})
    if not isinstance(common, dict):
        raise ValueError("Expected 'common' in .dotignore.yaml to be a mapping")
    mapping_patterns.extend(common.get("mapping", []))
    sourcing_patterns.extend(common.get("sourcing", []))

    hosts = data.get("hosts", {})
    if not isinstance(hosts, dict):
        raise ValueError("Expected 'hosts' in .dotignore.yaml to be a mapping")
    host_data = hosts.get(host, {})
    if host_data and not isinstance(host_data, dict):
        raise ValueError(
            f"Expected host entry for '{host}' in .dotignore.yaml to be a mapping"
        )
    mapping_patterns.extend(host_data.get("mapping", []))
    sourcing_patterns.extend(host_data.get("sourcing", []))

    return _compile_ignore_patterns(mapping_patterns), _compile_ignore_patterns(
        sourcing_patterns
    )


def should_ignore(rel_path: str, ignore_patterns: list[Any]) -> bool:
    """Check if a relative path matches any ignore pattern."""
    normalized = rel_path.replace(os.sep, "/")
    variants = _path_and_parent_variants(normalized)
    for pattern in ignore_patterns:
        if hasattr(pattern, "fullmatch"):
            if any(pattern.fullmatch(candidate) for candidate in variants):
                return True
            continue
        compiled = re.compile(fnmatch.translate(str(pattern)))
        if any(compiled.fullmatch(candidate) for candidate in variants):
            return True
    return False


def _get_path_mtime(path: Path) -> float:
    if not path.exists():
        return 0.0
    return path.stat().st_mtime


def _tracked_input_paths() -> dict[str, Path]:
    paths: dict[str, Path] = {
        "__hosts_config__": hosts_file(),
        "__ignore_config__": dotignore_file(),
        "__generated_config__": config_file(),
    }
    for index, legacy in enumerate(legacy_hosts_files(), start=1):
        paths[f"__legacy_hosts_{index}__"] = legacy
    for index, legacy in enumerate(legacy_dotignore_files(), start=1):
        paths[f"__legacy_ignore_{index}__"] = legacy
    for index, legacy in enumerate(legacy_config_files(), start=1):
        paths[f"__legacy_config_{index}__"] = legacy
    return paths


def _looks_like_legacy_builder_state(data: object) -> bool:
    if not isinstance(data, dict) or not data:
        return False
    required = {"__hosts_config__", "__ignore_config__", "__generated_config__"}
    if not required.issubset(data):
        return False
    return all(isinstance(key, str) for key in data)


def migrate_legacy_builder_state(destination: Path, legacy: Path | None = None) -> Path:
    """Copy recognizable legacy builder state to the namespaced path, then archive it."""
    destination = Path(destination)
    legacy_path = Path(legacy or legacy_state_file())
    if destination.exists() or not legacy_path.exists():
        return destination
    try:
        data = load_json(legacy_path)
    except (OSError, TypeError, json.JSONDecodeError):
        return destination
    if not _looks_like_legacy_builder_state(data):
        return destination
    dump_json(destination, data)
    backup = legacy_path.with_name(f"{legacy_path.name}.migrated.bak")
    index = 1
    while backup.exists():
        backup = legacy_path.with_name(f"{legacy_path.name}.migrated.{index}.bak")
        index += 1
    try:
        legacy_path.replace(backup)
    except OSError:
        # The namespaced state is already durable; leaving the legacy file in place
        # is safe and prevents a migration cleanup failure from losing state.
        pass
    return destination


def _save_builder_state(path: Path, state: dict[str, Any]) -> None:
    dump_json(path, state)


def should_build_for_hosts(args, dotfiles_dir, hosts, state_file):
    """Check if build should run based on directory and config input changes."""
    if getattr(args, "refresh", getattr(args, "update", False)):
        return True

    config_file_path = config_file()
    if not config_file_path.exists() or not state_file.exists():
        return True

    try:
        state = load_json(state_file)
    except (json.JSONDecodeError, FileNotFoundError, TypeError):
        return True

    common_dir_path = common_dir()
    if common_dir_path.exists():
        common_mtime = state.get("common", 0)
        current_mtime = get_dir_mtime(common_dir_path)
        if current_mtime > common_mtime:
            return True

    for host in hosts:
        host_dir_path = host_dir(host)
        if host_dir_path.exists():
            host_mtime = state.get(host, 0)
            current_mtime = get_dir_mtime(host_dir_path)
            if current_mtime > host_mtime:
                return True

    for key, path in _tracked_input_paths().items():
        current_mtime = _get_path_mtime(path)
        if current_mtime > state.get(key, 0):
            return True

    return False


def get_dir_mtime(directory):
    """Get the latest modification time for a directory recursively."""
    if not directory.exists():
        return 0
    return max(
        (f.stat().st_mtime for f in directory.rglob("*") if f.is_file()), default=0
    )


def scan_directory(
    path: Path,
    rel_path: Path,
    scope_name: str,
    dest_dict: Dict[str, Dict[str, Any]],
    ignore_patterns: list[str],
) -> None:
    """Convention-based directory mapping with explicit special handling."""
    if rel_path.name == "sourcing":
        for fp in sorted(path.rglob("*")):
            if not fp.is_file():
                continue
            inner_rel = fp.relative_to(path.parent)
            rel_str = str(inner_rel)
            if should_ignore(rel_str, ignore_patterns):
                continue
            if scope_name == "common" and rel_str == "config/dotcli":
                continue
            dest_dict[rel_str] = _make_entry(
                apply_mapping_rules(inner_rel, scope_name, is_file=True),
                "file",
                category="sourcing",
                source=fp,
                include_ignore_hosts=scope_name == "common",
            )
        return

    if rel_path.name == "home_sourcing":
        for fp in sorted(path.iterdir()):
            if not fp.is_file():
                continue
            inner_rel = fp.relative_to(path.parent)
            rel_str = str(inner_rel)
            if should_ignore(rel_str, ignore_patterns):
                continue
            if scope_name == "common" and rel_str == "config/dotcli":
                continue
            target = _normalize_home_sourcing_target(inner_rel)
            dest_dict[rel_str] = _make_entry(
                target,
                "file",
                category="home_sourcing",
                source=fp,
                include_ignore_hosts=scope_name == "common",
            )
        return

    marker = path / ".symlink_content"
    if marker.exists():
        for item in path.iterdir():
            if item.name == ".symlink_content":
                continue
            inner_rel = rel_path / item.name
            rel_str = str(inner_rel)
            if should_ignore(rel_str, ignore_patterns):
                continue
            if scope_name == "common" and rel_str == "config/dotcli":
                continue
            if item.is_file():
                target = apply_mapping_rules(inner_rel, scope_name, is_file=True)
                dest_dict[rel_str] = _make_entry(target, "file", source=item)
            elif item.is_dir():
                target = apply_mapping_rules(inner_rel, scope_name, is_file=False)
                dest_dict[rel_str] = _make_entry(target, "dir")
        return

    target = apply_mapping_rules(rel_path, scope_name, is_file=False)
    if target is not None or (
        target is None
        and str(rel_path)
        not in ["sourcing", "bin", "completions", "home_sourcing", "config"]
    ):
        if scope_name == "common" and str(rel_path) == "config/dotcli":
            return
        dest_dict[str(rel_path)] = _make_entry(
            target, "dir", include_ignore_hosts=scope_name == "common"
        )


def scan_file(
    path: Path, rel_path: Path, scope_name: str, dest_dict: Dict[str, Dict[str, Any]]
) -> None:
    """File mapping rules."""
    parts = rel_path.parts
    if "sourcing" in parts:
        return
    if (path.parent / ".symlink_content").exists():
        return

    category = None
    if "home_sourcing" in parts:
        target = _normalize_home_sourcing_target(rel_path)
        category = "home_sourcing"
    else:
        target = apply_mapping_rules(rel_path, scope_name, is_file=True)

    if target is not None:
        dest_dict[str(rel_path)] = _make_entry(
            target,
            "file",
            category=category,
            source=path,
            include_ignore_hosts=scope_name == "common",
        )


def scan_files(dotfiles_dir, host, *, read_only: bool = False) -> Dict[str, Any]:
    """Scan directories and return structured mappings."""
    mappings: Dict[str, Any] = {"common": {}, "hosts": {host: {}}}
    mapping_patterns, _ = load_ignore_patterns(
        dotfiles_dir, host, read_only=read_only
    )

    def scan_scope(scope_dir, scope_name, dest_dict: Dict[str, Dict[str, Any]]):
        if not scope_dir.exists():
            return

        # Only iterate the *top-level entries* in this scope
        for path in scope_dir.iterdir():
            rel = path.relative_to(scope_dir)
            rel_str = str(rel)

            # Skip if matches ignore patterns
            if should_ignore(rel_str, mapping_patterns):
                continue
            # Keep the runtime dotcli state tree out of the generated symlink plan.
            if scope_name == "common" and rel_str == "config/dotcli":
                continue

            if path.is_dir():
                scan_directory(path, rel, scope_name, dest_dict, mapping_patterns)
            else:
                scan_file(path, rel, scope_name, dest_dict)

    scan_scope(common_dir(), "common", mappings["common"])
    scan_scope(host_dir(host), host, mappings["hosts"][host])

    return mappings


def apply_mapping_rules(
    rel_path: Path, scope: str, is_file: bool = True
) -> Optional[str]:
    """Apply convention-based mapping rules to determine target path under $HOME."""
    parts = list(rel_path.parts)
    filename = rel_path.name

    if "home_sourcing" in parts[:-1]:
        return _normalize_home_sourcing_target(rel_path)

    if "config" in parts[:-1] or (parts and parts[0] == "config"):
        relative = (
            rel_path.parts[1:]
            if parts and parts[0] == "config"
            else parts[parts.index("config") + 1 :]
        )
        return str(Path(".config").joinpath(*relative)) if relative else ".config"

    if "sourcing" in parts[:-1]:
        return (
            str(Path(COMMON_ENV_DIR) / filename)
            if scope == "common"
            else str(Path(filename))
        )

    if "bin" in parts[:-1]:
        return str(
            Path(".local/bin")
            / ("common" if scope == "common" else "specific")
            / filename
        )

    if "completions" in parts[:-1]:
        return str(
            Path(".completions")
            / ("common" if scope == "common" else "specific")
            / filename
        )

    if is_file and len(parts) > 1 and parts[0] == "bin":
        return str(
            Path(".local/bin")
            / ("common" if scope == "common" else "specific")
            / filename
        )

    if is_file and len(parts) > 1 and parts[0] == "completions":
        return str(
            Path(".completions")
            / ("common" if scope == "common" else "specific")
            / filename
        )

    if is_file and len(parts) > 1 and parts[0] == "sourcing":
        return (
            str(Path(COMMON_ENV_DIR) / filename)
            if scope == "common"
            else str(Path(filename))
        )

    if is_file and len(parts) > 1 and parts[0] == "config":
        return str(Path(".config").joinpath(*parts[1:]))

    if not is_file and str(rel_path) == "bin":
        return ".local/bin/common" if scope == "common" else ".local/bin/specific"

    if not is_file and str(rel_path) == "completions":
        return COMPLETIONS_COMMON_DIR if scope == "common" else COMPLETIONS_SPECIFIC_DIR

    if not is_file and str(rel_path) == "config":
        return ".config"

    if not is_file and str(rel_path) in [
        "sourcing",
        "bin",
        "completions",
        "home_sourcing",
        "config",
    ]:
        return None

    return None


def _infer_entry_type_from_source(source_path: Path) -> str:
    return "dir" if source_path.is_dir() else "file"


def _normalize_entry(
    key: str, value: Any, source_path: Path, include_ignore_hosts: bool = False
) -> dict[str, Any] | None:
    if isinstance(value, str):
        entry = {"target": value, "type": _infer_entry_type_from_source(source_path)}
        if include_ignore_hosts:
            entry["ignore_hosts"] = []
        if infer_executable_from_source(source_path):
            entry["executable"] = True
        return entry
    if isinstance(value, dict):
        entry = dict(value)
        entry.setdefault("type", _infer_entry_type_from_source(source_path))
        if include_ignore_hosts:
            entry.setdefault("ignore_hosts", [])
        if infer_executable_from_source(source_path):
            entry.setdefault("executable", True)
        return entry
    return None


def normalize_config(config: Dict[str, Any]) -> Dict[str, Any]:
    """Convert legacy config shapes to normalized dict entries using source filesystem data."""
    common_config = config.get("common")
    if isinstance(common_config, dict):
        for key, value in list(common_config.items()):
            source_path = common_dir() / key
            normalized = _normalize_entry(
                key, value, source_path, include_ignore_hosts=True
            )
            if normalized is None:
                del common_config[key]
            else:
                common_config[key] = normalized

    hosts_config = config.get("hosts")
    if isinstance(hosts_config, dict):
        for host_name, host_value in list(hosts_config.items()):
            if not isinstance(host_value, dict):
                continue
            file_map = host_value.get("files", host_value)
            if not isinstance(file_map, dict):
                continue
            for key, value in list(file_map.items()):
                source_path = host_dir(host_name) / key
                normalized = _normalize_entry(key, value, source_path)
                if normalized is None:
                    del file_map[key]
                else:
                    file_map[key] = normalized
            if "files" not in host_value:
                metadata = {
                    k: v
                    for k, v in host_value.items()
                    if k != "files" and not isinstance(v, dict)
                }
                hosts_config[host_name] = {**metadata, "files": file_map}
    return config


def dump_json_with_comments(data, file, indent=2):
    """
    Dump JSON with comments indicating type for mappings.
    Ensures commas are placed BEFORE comments.
    Example:
        "bin": ".local/bin/common", // dir
    """

    def write_value(val, level):
        if val is None:
            file.write("null")
        elif isinstance(val, str):
            file.write(f'"{val}"')
        elif isinstance(val, bool):
            file.write("true" if val else "false")
        elif isinstance(val, (int, float)):
            file.write(str(val))
        elif isinstance(val, dict):
            write_object(val, level)
        elif isinstance(val, list):
            write_list(val, level)
        else:
            raise TypeError(f"Unsupported type: {type(val)}")

    def write_object(obj, level):
        indent_str = " " * (level * indent)
        file.write("{\n")

        items = list(obj.items())
        for i, (key, value) in enumerate(items):
            is_last = i == len(items) - 1

            file.write(indent_str + " " * indent)
            file.write(f'"{key}": ')

            if isinstance(value, dict) and "type" in value and "target" in value:
                # write the full dict
                write_value(value, level + 1)
                if not is_last:
                    file.write(",")
                file.write("\n")
            else:
                write_value(value, level + 1)
                if not is_last:
                    file.write(",")
                file.write("\n")

        file.write(indent_str + "}")

    def write_list(lst, level):
        indent_str = " " * (level * indent)
        file.write("[\n")

        for i, item in enumerate(lst):
            is_last = i == len(lst) - 1
            file.write(indent_str + " " * indent)
            write_value(item, level + 1)
            if not is_last:
                file.write(",")
            file.write("\n")

        file.write(indent_str + "]")

    write_value(data, 0)
    file.write("\n")


def _merge_file_entry(
    base_entry: dict[str, Any], override_entry: Any
) -> dict[str, Any]:
    if isinstance(override_entry, str):
        merged = dict(base_entry)
        merged["target"] = override_entry
        return merged
    if isinstance(override_entry, dict):
        merged = dict(base_entry)
        merged.update(override_entry)
        return merged
    return dict(base_entry)


def generate_dotsyncrc(
    dotfiles_dir,
    mappings: Dict[str, Any],
    host: str,
    existing_config: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """Generate a pruned dotclirc.yaml config for a single host using old convention logic plus explicit overrides."""
    config: Dict[str, Any] = {"common": {}, "hosts": {}}
    existing_config = normalize_config(existing_config or {})

    metadata: Dict[str, Any] = {}
    try:
        all_metadata = _load_hosts_config()
        metadata = cast(Dict[str, Any], all_metadata.get(host, {}))
    except ValueError as exc:
        _legacy_stderr(f"Warning: {exc}")

    existing_common = (
        existing_config.get("common", {})
        if isinstance(existing_config.get("common"), dict)
        else {}
    )
    for key, value in mappings.get("common", {}).items():
        config["common"][key] = _merge_file_entry(value, existing_common.get(key))

    existing_hosts = (
        existing_config.get("hosts", {})
        if isinstance(existing_config.get("hosts"), dict)
        else {}
    )
    existing_host_config = (
        existing_hosts.get(host, {})
        if isinstance(existing_hosts.get(host), dict)
        else {}
    )
    existing_host_files = (
        existing_host_config.get("files", {})
        if isinstance(existing_host_config.get("files"), dict)
        else {}
    )

    host_files = {}
    for key, value in mappings.get("hosts", {}).get(host, {}).items():
        host_files[key] = _merge_file_entry(value, existing_host_files.get(key))

    # preserve explicit-only host entries that are not generated by conventions
    for key, value in existing_host_files.items():
        if key not in host_files and key not in mappings.get("hosts", {}).get(host, {}):
            host_files[key] = value

    config["hosts"][host] = {**metadata, "files": host_files}
    return config


def _build_sourcing_manifest(
    files: Dict[str, Dict[str, Any]], host: str
) -> list[dict[str, Any]]:
    manifest: dict[str, dict[str, Any]] = {}
    items = list(files.items())
    for rel_path, entry in items:
        if not isinstance(entry, dict):
            continue
        if not _entry_for_host(entry, host):
            continue
        category = entry.get("category")
        if category == "sourcing":
            target = entry.get("target")
            if not isinstance(target, str):
                continue
            logical_key = f"sourcing:{_sourcing_logical_name(rel_path)}"
            manifest[logical_key] = {
                "target": str(Path(HOME_DIR) / target),
                "order": _infer_order(entry, rel_path),
                "category": category,
            }
        elif category == "home_sourcing" and bool(entry.get("sourced")):
            target = entry.get("target")
            if not isinstance(target, str):
                continue
            logical_key = f"home:{target}"
            manifest[logical_key] = {
                "target": str(Path(HOME_DIR) / target),
                "order": 100 + _infer_order(entry, rel_path),
                "category": category,
            }
    return sorted(manifest.values(), key=lambda item: (item["order"], item["target"]))


def generate_sourcing_sh(dotfiles_dir, host, files, dry_run=False):
    """Generate host-specific sourcing.sh from normalized sourceable entries."""
    sourcing_dir_path = sourcing_dir(host)
    sourcing_file_path = sourcing_file(sourcing_dir_path)

    if not dry_run:
        sourcing_dir_path.mkdir(parents=True, exist_ok=True)

    manifest = _build_sourcing_manifest(files, host)

    content = "#!/bin/bash\n\n"
    content += "# Generated by dotcli. Do not edit.\n"
    content += "# Common fragments are loaded before host-specific overrides.\n\n"
    content += (
        'export PATH="$HOME/.local/bin/common:$HOME/.local/bin/specific:$PATH"\n\n'
    )
    content += (
        "fpath=($HOME/.completions/common $HOME/.completions/specific $fpath)\n\n"
    )
    content += "# Source files\n"
    for item in manifest:
        content += f'[ -f "{item["target"]}" ] && source "{item["target"]}"\n'

    if dry_run:
        _legacy_stdout(f"Would write sourcing file to {sourcing_file_path}")
        _legacy_stdout(content)
        return

    sourcing_file_path.write_text(content, encoding="utf-8")


def deep_merge(base: Dict[str, Any], incoming: Dict[str, Any]) -> Dict[str, Any]:
    result: Dict[str, Any] = {
        "common": dict(base.get("common", {})),
        "hosts": dict(base.get("hosts", {})),
    }
    result["common"].update(incoming.get("common", {}))
    for host_name, host_files in incoming.get("hosts", {}).items():
        merged_host = dict(result["hosts"].get(host_name, {}))
        merged_host.update(host_files)
        result["hosts"][host_name] = merged_host
    return result


def backup_files(dotfiles_dir, dry_run=False):
    """No-op placeholder retained for backward compatibility."""
    return


def _selected_host(for_host: str | None = None) -> str:
    selected = validate_host_id((for_host or get_host()).strip(), "host")
    if not selected or selected == "unknown":
        details = host_detection_details()
        raise ValueError(
            "Could not resolve the current host. "
            f"Detection reason: {details['reason']}. "
            "Set DOTCLI_HOST or pass --for-host."
        )
    return selected


def _generate_impl(args, *, apply_targets: bool = False) -> dict[str, Any]:
    from .symlinks import create_symlinks
    from .zsh import render_zsh, startup_doctor

    dotfiles_dir = DOTFILES_DIR
    dry_run = bool(getattr(args, "dry_run", False))
    hosts = get_hosts(read_only=dry_run)
    current_host = _selected_host(getattr(args, "for_host", None))
    target_hosts = hosts if getattr(args, "all_hosts", False) else [current_host]
    if current_host not in hosts:
        raise ValueError(f"Host '{current_host}' is not enabled in hosts.yaml")

    if getattr(args, "verbose", False):
        _legacy_stdout(f"Hosts: {hosts}")
        _legacy_stdout(f"Selected host: {current_host}")
        _legacy_stdout(f"Target hosts: {target_hosts}")
        _legacy_stdout(f"Dotfiles dir: {dotfiles_dir}")

    state_file_path = state_file(dotfiles_dir)
    if not dry_run:
        migrate_legacy_builder_state(state_file_path)
    refresh = bool(getattr(args, "refresh", False))
    if (
        not getattr(args, "dry_run", False)
        and not should_build_for_hosts(args, dotfiles_dir, hosts, state_file_path)
        and not refresh
    ):
        _legacy_stdout("Generation skipped: No changes detected")
        return {"host": current_host, "generated": False, "applied": False}

    if not getattr(args, "dry_run", False):
        backup_files(dotfiles_dir, getattr(args, "dry_run", False))
        if getattr(args, "delete_generated", False):
            shutil.rmtree(generated_shell_dir(), ignore_errors=True)

    all_scanned_mappings: Dict[str, Any] = {"common": {}, "hosts": {}}
    for host in hosts:
        scanned_mappings = scan_files(dotfiles_dir, host, read_only=dry_run)
        all_scanned_mappings["common"].update(scanned_mappings.get("common", {}))
        all_scanned_mappings["hosts"][host] = scanned_mappings.get("hosts", {}).get(
            host, {}
        )

    config_file_path = config_file()
    existing_config: Dict[str, Any] = {}
    try:
        existing_config = _load_dotclirc_config(read_only=dry_run)
    except ValueError as exc:
        _legacy_stderr(f"Warning: {exc}")

    new_config = {"common": {}, "hosts": {}}
    for host_name in hosts:
        host_config = generate_dotsyncrc(
            dotfiles_dir, all_scanned_mappings, host_name, existing_config
        )
        if not new_config["common"]:
            new_config["common"] = host_config.get("common", {})
        new_config["hosts"][host_name] = host_config["hosts"][host_name]

    if getattr(args, "dry_run", False):
        _legacy_stdout(
            f"Would write split dotclirc fragments under {dotclirc_dir(config_file_path)}"
        )
        dump_yaml_to_stream(new_config, sys.stdout)
    else:
        save_dotclirc(new_config, config_file_path)

    for host in target_hosts:
        flat_files: Dict[str, Any] = {}
        flat_files.update(all_scanned_mappings.get("common", {}))
        flat_files.update(all_scanned_mappings.get("hosts", {}).get(host, {}))
        generate_sourcing_sh(
            dotfiles_dir, host, flat_files, getattr(args, "dry_run", False)
        )

    if dry_run:
        # render_zsh and the legacy symlink planner own loader references that
        # normally auto-migrate legacy config. Temporarily replace only those
        # loader references so dry-run stays a filesystem invariant while still
        # producing the same render/symlink plan.
        from . import symlinks as symlinks_module
        from . import zsh as zsh_module

        original_zsh_hosts = zsh_module._load_hosts_config
        original_zsh_dotclirc = zsh_module._load_dotclirc
        original_symlink_loader = symlinks_module.load_symlink_config
        zsh_module._load_hosts_config = lambda: dict(
            _load_hosts_config(read_only=True)
        )
        zsh_module._load_dotclirc = lambda: dict(
            _load_dotclirc_config(read_only=True)
        )
        symlinks_module.load_symlink_config = lambda path, legacy_paths: dict(
            load_dotclirc_read_only(Path(path), legacy_paths)
        )
        try:
            render_zsh(current_host, dry_run=True)
            if apply_targets:
                create_symlinks(
                    host=current_host,
                    all_hosts=False,
                    dry_run=True,
                    verbose=getattr(args, "verbose", False),
                    quiet=getattr(args, "quiet", False),
                    force=getattr(args, "force", False),
                )
                # Keep read-only loaders installed through doctor/inspection as
                # well: an apply dry-run must not migrate while merely checking
                # the plan it just produced.
                issues = startup_doctor(current_host)
                if issues:
                    for issue in issues:
                        _legacy_stdout(f"apply doctor: {issue}")
        finally:
            zsh_module._load_hosts_config = original_zsh_hosts
            zsh_module._load_dotclirc = original_zsh_dotclirc
            symlinks_module.load_symlink_config = original_symlink_loader
    else:
        render_zsh(current_host, dry_run=False)
        if apply_targets:
            create_symlinks(
                host=current_host,
                all_hosts=False,
                dry_run=False,
                verbose=getattr(args, "verbose", False),
                quiet=getattr(args, "quiet", False),
                force=getattr(args, "force", False),
            )
            issues = startup_doctor(current_host)
            if issues:
                for issue in issues:
                    _legacy_stdout(f"apply doctor: {issue}")

    state = {}
    common_dir_path = common_dir()
    if common_dir_path.exists():
        state["common"] = get_dir_mtime(common_dir_path)
    for host in hosts:
        host_dir_path = host_dir(host)
        if host_dir_path.exists():
            state[host] = get_dir_mtime(host_dir_path)
    for key, path in _tracked_input_paths().items():
        state[key] = _get_path_mtime(path)

    if not getattr(args, "dry_run", False):
        _save_builder_state(state_file_path, state)

    _legacy_stdout("Apply complete" if apply_targets else "Generate complete")
    return {"host": current_host, "generated": True, "applied": apply_targets}


def generate_main(args):
    return _generate_impl(args, apply_targets=False)


def apply_main(args):
    return _generate_impl(args, apply_targets=True)


def build_main(args):
    legacy_args = SimpleNamespace(
        for_host=getattr(args, "for_host", None),
        all_hosts=getattr(args, "all_hosts", False),
        verbose=getattr(args, "verbose", False),
        quiet=getattr(args, "quiet", False),
        dry_run=getattr(args, "dry_run", False),
        refresh=getattr(args, "refresh", getattr(args, "update", False)),
        force=getattr(args, "force", False),
    )
    return generate_main(legacy_args)
