"""
Dotfile Build System

A command-line tool for managing dotfiles with host-specific configurations,
special mapping rules, and automatic sourcing.sh generation.
"""

from __future__ import annotations

import argparse as _argparse
import fnmatch
import hashlib
import json
import os
import re
import shlex
import subprocess as _subprocess
import sys
from datetime import datetime as _datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from rich.console import Console as _Console

from dotcli.runtime_context import runtime_path

from .asset_transactions import FilesystemTransaction, transaction_unlink
from .config_io import (
    _backup_legacy_file,
    atomic_write_text,
    dump_json,
    dump_yaml_to_stream,
    load_json,
    load_validated_yaml_with_legacy_migration,
)
from .config_io import (
    dump_yaml as _dump_yaml,
)
from .config_validation import (
    format_config_error,
    validate_dotignore_config,
    validate_hosts_config,
)
from .config_validation import (
    validate_dotclirc_config as _validate_dotclirc_config,
)
from .dotclirc_manager import (
    dotclirc_dir,
    dotclirc_fragments_exist,
    load_dotclirc,
    save_dotclirc,
)
from .errors import ExternalServiceError, ManifestValueError
from .execution_progress import declare_plan, execute_unit, local_unit
from .host_resolution import get_host as resolve_current_host
from .host_resolution import host_detection_details
from .invariants import enabled_host_names, validate_host_id
from .paths import (
    COMMON_ENV_DIR,
    COMPLETIONS_COMMON_DIR,
    COMPLETIONS_SPECIFIC_DIR,
    CONFIG_FILE_NAME,
    DOTFILES_DIR,
    HOME_DIR,
    common_dir,
    config_file,
    dotignore_file,
    generated_shell_dir,
    generated_shell_file,
    host_dir,
    hosts_file,
    legacy_config_files,
    legacy_dotignore_files,
    legacy_hosts_files,
    legacy_state_file,
    sourcing_file,
    state_file,
)
from .paths import (
    backup_dir as _backup_dir,
)
from .paths import (
    sourcing_dir as _sourcing_dir,
)
from .paths import (
    zsh_config as _zsh_config,
)
from .read_only_config import load_dotclirc_read_only, load_mapping_read_only

# Preserve established module-level imports for existing callers.
Console = _Console
argparse = _argparse
backup_dir = _backup_dir
datetime = _datetime
dump_yaml = _dump_yaml
sourcing_dir = _sourcing_dir
subprocess = _subprocess
validate_dotclirc_config = _validate_dotclirc_config
zsh_config = _zsh_config


HOST_METADATA_KEYS = {
    "enabled",
    "ssh_host",
    "chroot_path",
    "kind",
    "wake_method",
    "wake_port",
    "ip",
    "port",
    "user",
    "home",
}


BUILDER_STATE_SCHEMA_VERSION = 2
BUILDER_RENDERER_VERSION = "ov05-current-zsh-bootstrap-v1"
BUILDER_STATE_META_KEY = "__builder_state__"
GENERATED_PROVENANCE = "generated"
EXPLICIT_PROVENANCE = "explicit"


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
    return host not in exclude_hosts


def _normalize_home_sourcing_target(rel_path: Path) -> str:
    if len(rel_path.parts) != 2:
        raise ValueError(
            f"home_sourcing only supports direct child files automatically: {rel_path}"
        )
    name = rel_path.name
    if name.startswith("."):
        return name
    if name.endswith((".sh", ".zsh", ".bash")):
        return f".{Path(name).stem}"
    raise ValueError(
        f"home_sourcing file {rel_path} must either start with '.' or use a shell-style extension "
        "(.sh/.zsh/.bash), otherwise add an explicit target in dotclirc.yaml"
    )


def _sourcing_logical_name(rel_path: str) -> str:
    """Preserve the full sourcing-relative identity, not only the basename."""
    normalized = Path(rel_path.replace(os.sep, "/")).as_posix()
    if normalized.startswith("sourcing/"):
        return normalized[len("sourcing/") :]
    return normalized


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
    entry: dict[str, Any] = {
        "target": target,
        "type": file_type,
        "provenance": GENERATED_PROVENANCE,
    }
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


def _is_default_dotfiles_root(dotfiles_dir: Path) -> bool:
    return Path(dotfiles_dir) == Path(runtime_path("dotfiles", DOTFILES_DIR))


def _config_path(dotfiles_dir: Path) -> Path:
    if _is_default_dotfiles_root(dotfiles_dir):
        return config_file()
    return (
        Path(dotfiles_dir) / "bin" / runtime_path("config_filename", CONFIG_FILE_NAME)
    )


def _legacy_config_paths(dotfiles_dir: Path) -> list[Path]:
    if _is_default_dotfiles_root(dotfiles_dir):
        return list(legacy_config_files())
    root = Path(dotfiles_dir) / "bin"
    return [root / "dotclirc.json", root / "dotclirc.json5"]


def _hosts_path(dotfiles_dir: Path) -> Path:
    if _is_default_dotfiles_root(dotfiles_dir):
        return hosts_file()
    return Path(dotfiles_dir) / "bin" / "hosts.yaml"


def _legacy_hosts_paths(dotfiles_dir: Path) -> list[Path]:
    if _is_default_dotfiles_root(dotfiles_dir):
        return list(legacy_hosts_files())
    root = Path(dotfiles_dir) / "bin"
    return [root / "hosts.json", root / "hosts.json5"]


def _dotignore_path(dotfiles_dir: Path) -> Path:
    if _is_default_dotfiles_root(dotfiles_dir):
        return dotignore_file()
    return Path(dotfiles_dir) / ".dotignore.yaml"


def _legacy_dotignore_paths(dotfiles_dir: Path) -> list[Path]:
    if _is_default_dotfiles_root(dotfiles_dir):
        return list(legacy_dotignore_files())
    root = Path(dotfiles_dir)
    return [root / ".dotignore.json", root / ".dotignore.json5"]


def _common_path(dotfiles_dir: Path) -> Path:
    if _is_default_dotfiles_root(dotfiles_dir):
        return common_dir()
    return Path(dotfiles_dir) / "common"


def _host_path(dotfiles_dir: Path, host: str) -> Path:
    if _is_default_dotfiles_root(dotfiles_dir):
        return host_dir(host)
    return Path(dotfiles_dir) / validate_host_id(host)


def _load_hosts_config(
    *, read_only: bool = False, dotfiles_dir: Path | None = None
) -> dict[str, Any]:
    """Load hosts config from the requested repository root."""
    root = Path(dotfiles_dir or runtime_path("dotfiles", DOTFILES_DIR))
    path = _hosts_path(root)
    legacy = _legacy_hosts_paths(root)
    try:
        if read_only:
            data = load_mapping_read_only(path, legacy, validate_hosts_config)
        else:
            data = load_validated_yaml_with_legacy_migration(
                path, legacy, validate_hosts_config
            )
    except (
        FileNotFoundError,
        RuntimeError,
        TypeError,
        ValueError,
        json.JSONDecodeError,
    ) as exc:
        raise ValueError(format_config_error(exc, path)) from exc
    return cast(dict[str, Any], data)


def _load_ignore_config(
    dotfiles_dir: Path, *, read_only: bool = False
) -> dict[str, Any]:
    """Load ignore config from the requested repository root."""
    root = Path(dotfiles_dir)
    ignore_path = _dotignore_path(root)
    legacy_paths = _legacy_dotignore_paths(root)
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
    return cast(dict[str, Any], data)


def _load_dotclirc_config(
    *, read_only: bool = False, dotfiles_dir: Path | None = None
) -> dict[str, Any]:
    """Load Dotclirc from the requested repository without path-global drift."""
    root = Path(dotfiles_dir or runtime_path("dotfiles", DOTFILES_DIR))
    config_path = _config_path(root)
    legacy = _legacy_config_paths(root)
    try:
        if read_only:
            data = load_dotclirc_read_only(config_path, legacy)
        else:
            data = load_dotclirc(config_path, legacy)
    except (
        FileNotFoundError,
        RuntimeError,
        TypeError,
        ValueError,
        json.JSONDecodeError,
    ) as exc:
        raise ValueError(format_config_error(exc, config_path)) from exc
    return cast(dict[str, Any], data)


def get_hosts(*, read_only: bool = False, dotfiles_dir: Path | None = None):
    """Get enabled build hosts from the requested repository root."""
    if dotfiles_dir is None:
        data = _load_hosts_config(read_only=True) if read_only else _load_hosts_config()
    else:
        data = _load_hosts_config(read_only=read_only, dotfiles_dir=dotfiles_dir)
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

    data = _load_ignore_config(dotfiles_dir, read_only=read_only)

    common = data.get("common", {})
    if not isinstance(common, dict):
        raise ManifestValueError("Expected 'common' in .dotignore.yaml to be a mapping")
    mapping_patterns.extend(common.get("mapping", []))
    sourcing_patterns.extend(common.get("sourcing", []))

    hosts = data.get("hosts", {})
    if not isinstance(hosts, dict):
        raise ManifestValueError("Expected 'hosts' in .dotignore.yaml to be a mapping")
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


def _path_fingerprint(path: Path) -> dict[str, Any]:
    """Return a deletion-sensitive, content-based fingerprint for a path."""
    target = Path(path)
    if target.is_symlink():
        return {
            "exists": True,
            "kind": "symlink",
            "target": os.readlink(target),
        }
    if not target.exists():
        return {"exists": False}
    if target.is_file():
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        return {
            "exists": True,
            "kind": "file",
            "sha256": digest,
            "size": target.stat().st_size,
        }
    if target.is_dir():
        digest = hashlib.sha256()
        count = 0
        for child in sorted(target.rglob("*"), key=lambda item: item.as_posix()):
            rel = child.relative_to(target).as_posix()
            if child.is_symlink():
                record = f"L\0{rel}\0{os.readlink(child)}\0".encode()
            elif child.is_file():
                record = (
                    f"F\0{rel}\0{child.stat().st_size}\0".encode()
                    + hashlib.sha256(child.read_bytes()).digest()
                )
                count += 1
            elif child.is_dir():
                record = f"D\0{rel}\0".encode()
            else:
                continue
            digest.update(record)
        return {
            "exists": True,
            "kind": "dir",
            "sha256": digest.hexdigest(),
            "files": count,
        }
    return {"exists": True, "kind": "other"}


def _tracked_input_paths(dotfiles_dir: Path | None = None) -> dict[str, Path]:
    root = Path(dotfiles_dir or runtime_path("dotfiles", DOTFILES_DIR))
    config_path = _config_path(root)
    paths: dict[str, Path] = {
        "__hosts_config__": _hosts_path(root),
        "__ignore_config__": _dotignore_path(root),
        "__generated_config__": config_path,
        "__generated_fragments__": dotclirc_dir(config_path),
    }
    for index, legacy in enumerate(_legacy_hosts_paths(root), start=1):
        paths[f"__legacy_hosts_{index}__"] = legacy
    for index, legacy in enumerate(_legacy_dotignore_paths(root), start=1):
        paths[f"__legacy_ignore_{index}__"] = legacy
    for index, legacy in enumerate(_legacy_config_paths(root), start=1):
        paths[f"__legacy_config_{index}__"] = legacy
    return paths


def _builder_state_meta() -> dict[str, Any]:
    return {
        "schema_version": BUILDER_STATE_SCHEMA_VERSION,
        "renderer_version": BUILDER_RENDERER_VERSION,
    }


def _generated_output_paths(dotfiles_dir: Path, hosts: list[str]) -> dict[str, Path]:
    root = Path(dotfiles_dir)
    outputs: dict[str, Path] = {
        "__generated_zsh_current__": generated_shell_file("current.zsh"),
    }
    for host in hosts:
        safe_host = validate_host_id(host, "host")
        outputs[f"__sourcing_output__:{safe_host}"] = sourcing_file(
            _host_path(root, safe_host)
        )
    return outputs


def _generated_output_health(path: Path) -> dict[str, Any]:
    fingerprint = _path_fingerprint(path)
    healthy = bool(fingerprint.get("exists"))
    if path.name == "current.zsh" and path.is_file():
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            healthy = False
        else:
            healthy = (
                "# Generated by dotcli. Do not edit." in text
                and "DOTCLI_RUNTIME_HOST" in text
                and "DOTCLI_RUNTIME_CONTEXT_FILE" in text
            )
    elif path.name == "sourcing.sh" and path.is_file():
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            healthy = False
        else:
            healthy = (
                "generated/zsh/current.zsh" in text
                and ".common-env" not in text
                and "generated/zsh/zshrc" not in text
            )
    return {**fingerprint, "healthy": healthy}


def _expected_builder_state(dotfiles_dir: Path, hosts: list[str]) -> dict[str, Any]:
    root = Path(dotfiles_dir)
    expected: dict[str, Any] = {
        BUILDER_STATE_META_KEY: _builder_state_meta(),
        "common": _path_fingerprint(_common_path(root)),
    }
    for host in hosts:
        expected[validate_host_id(host, "host")] = _path_fingerprint(
            _host_path(root, host)
        )
    for key, path in _tracked_input_paths(root).items():
        expected[key] = _path_fingerprint(path)
    for key, path in _generated_output_paths(root, hosts).items():
        expected[key] = _generated_output_health(path)
    return expected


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
    with FilesystemTransaction([destination, legacy_path]) as transaction:
        dump_json(destination, data)
        _backup_legacy_file(legacy_path, transaction=transaction)
        transaction.commit()
    return destination


def _save_builder_state(path: Path, state: dict[str, Any]) -> None:
    with FilesystemTransaction([path]) as transaction:
        dump_json(path, state)
        transaction.commit()


def should_build_for_hosts(args, dotfiles_dir, hosts, state_file):
    """Check inputs and generated output health using versioned fingerprints."""
    if getattr(args, "refresh", getattr(args, "update", False)):
        return True

    root = Path(dotfiles_dir)
    config_path = _config_path(root)
    if (
        not config_path.exists() and not dotclirc_fragments_exist(config_path)
    ) or not Path(state_file).exists():
        return True

    try:
        state = load_json(Path(state_file))
    except (json.JSONDecodeError, FileNotFoundError, TypeError):
        return True

    if state.get(BUILDER_STATE_META_KEY) != _builder_state_meta():
        return True

    expected = _expected_builder_state(root, list(hosts))
    return any(state.get(key) != value for key, value in expected.items())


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
    dest_dict: dict[str, dict[str, Any]],
    ignore_patterns: list[Any],
    sourcing_ignore_patterns: list[Any] | None = None,
) -> None:
    """Convention-based directory mapping with category-specific ignores."""
    if rel_path.name == "sourcing":
        active_patterns = (
            sourcing_ignore_patterns
            if sourcing_ignore_patterns is not None
            else ignore_patterns
        )
        for fp in sorted(path.rglob("*")):
            if not fp.is_file():
                continue
            inner_rel = fp.relative_to(path.parent)
            rel_str = str(inner_rel)
            if should_ignore(rel_str, active_patterns):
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
    path: Path, rel_path: Path, scope_name: str, dest_dict: dict[str, dict[str, Any]]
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


def scan_files(dotfiles_dir, host, *, read_only: bool = False) -> dict[str, Any]:
    """Scan the explicitly supplied repository root with category ignores."""
    root = Path(dotfiles_dir)
    mappings: dict[str, Any] = {"common": {}, "hosts": {host: {}}}
    mapping_patterns, sourcing_patterns = load_ignore_patterns(
        root, host, read_only=read_only
    )

    def scan_scope(
        scope_dir: Path,
        scope_name: str,
        dest_dict: dict[str, dict[str, Any]],
    ) -> None:
        if not scope_dir.exists():
            return
        for path in sorted(scope_dir.iterdir(), key=lambda item: item.name):
            rel = path.relative_to(scope_dir)
            rel_str = str(rel)
            top_patterns = (
                sourcing_patterns if rel.name == "sourcing" else mapping_patterns
            )
            if should_ignore(rel_str, top_patterns):
                continue
            if scope_name == "common" and rel_str == "config/dotcli":
                continue
            if path.is_dir():
                scan_directory(
                    path,
                    rel,
                    scope_name,
                    dest_dict,
                    mapping_patterns,
                    sourcing_patterns,
                )
            else:
                scan_file(path, rel, scope_name, dest_dict)

    scan_scope(_common_path(root), "common", mappings["common"])
    scan_scope(_host_path(root, host), host, mappings["hosts"][host])
    return mappings


def apply_mapping_rules(rel_path: Path, scope: str, is_file: bool = True) -> str | None:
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
        index = parts.index("sourcing")
        remainder = parts[index + 1 :]
        relative = Path(*remainder) if remainder else Path(filename)
        return (
            str(Path(COMMON_ENV_DIR) / relative) if scope == "common" else str(relative)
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
        relative = Path(*parts[1:])
        return (
            str(Path(COMMON_ENV_DIR) / relative) if scope == "common" else str(relative)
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


def normalize_config(
    config: dict[str, Any], dotfiles_dir: Path | None = None
) -> dict[str, Any]:
    """Normalize legacy file maps while preserving recognized host metadata."""
    root = Path(dotfiles_dir or runtime_path("dotfiles", DOTFILES_DIR))
    common_config = config.get("common")
    if isinstance(common_config, dict):
        for key, value in list(common_config.items()):
            source_path = _common_path(root) / key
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
            metadata = {
                key: value
                for key, value in host_value.items()
                if key in HOST_METADATA_KEYS
            }
            if isinstance(host_value.get("files"), dict):
                file_map = dict(host_value["files"])
            else:
                file_map = {
                    key: value
                    for key, value in host_value.items()
                    if key not in HOST_METADATA_KEYS and key != "files"
                }
            for key, value in list(file_map.items()):
                source_path = _host_path(root, host_name) / key
                normalized = _normalize_entry(key, value, source_path)
                if normalized is None:
                    del file_map[key]
                else:
                    file_map[key] = normalized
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


def _is_generated_entry(entry: Any) -> bool:
    return isinstance(entry, dict) and entry.get("provenance") == GENERATED_PROVENANCE


def _explicit_only_entries(entries: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value for key, value in entries.items() if not _is_generated_entry(value)
    }


def _merge_file_entry(
    base_entry: dict[str, Any], override_entry: Any
) -> dict[str, Any]:
    if isinstance(override_entry, str):
        merged = dict(base_entry)
        merged["target"] = override_entry
        merged["provenance"] = EXPLICIT_PROVENANCE
        return merged
    if isinstance(override_entry, dict):
        merged = dict(base_entry)
        merged.update(override_entry)
        merged["provenance"] = override_entry.get("provenance", EXPLICIT_PROVENANCE)
        return merged
    return dict(base_entry)


def generate_dotsyncrc(
    dotfiles_dir,
    mappings: dict[str, Any],
    host: str,
    existing_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Merge convention discovery with explicit common/host configuration."""
    root = Path(dotfiles_dir)
    config: dict[str, Any] = {"common": {}, "hosts": {}}
    existing_config = normalize_config(existing_config or {}, root)

    all_metadata = _load_hosts_config(read_only=True, dotfiles_dir=root)
    metadata = cast(dict[str, Any], all_metadata.get(host, {}))

    existing_common = (
        existing_config.get("common", {})
        if isinstance(existing_config.get("common"), dict)
        else {}
    )
    for key, value in mappings.get("common", {}).items():
        config["common"][key] = _merge_file_entry(value, existing_common.get(key))
    # Preserve explicit-only common entries just like explicit-only host files.
    for key, value in _explicit_only_entries(existing_common).items():
        if key not in config["common"]:
            config["common"][key] = value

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

    host_files: dict[str, Any] = {}
    for key, value in mappings.get("hosts", {}).get(host, {}).items():
        host_files[key] = _merge_file_entry(value, existing_host_files.get(key))
    for key, value in _explicit_only_entries(existing_host_files).items():
        if key not in host_files:
            host_files[key] = value

    config["hosts"][host] = {**metadata, "files": host_files}
    return config


def _build_sourcing_manifest(
    files: dict[str, dict[str, Any]], host: str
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
                "target": str(Path(runtime_path("home", HOME_DIR)) / target),
                "order": _infer_order(entry, rel_path),
                "category": category,
            }
        elif category == "home_sourcing" and bool(entry.get("sourced")):
            target = entry.get("target")
            if not isinstance(target, str):
                continue
            logical_key = f"home:{target}"
            manifest[logical_key] = {
                "target": str(Path(runtime_path("home", HOME_DIR)) / target),
                "order": 100 + _infer_order(entry, rel_path),
                "category": category,
            }
    return sorted(manifest.values(), key=lambda item: (item["order"], item["target"]))


def _release_bootstrap_sourcing_sh(host: str, context: str = "user") -> str:
    safe_host = validate_host_id(host, "host")
    safe_context = str(context).strip() or "user"
    quoted_host = shlex.quote(safe_host)
    quoted_context = shlex.quote(safe_context)
    return "\n".join(
        [
            "#!/usr/bin/env zsh",
            "# Generated by dotcli. Do not edit.",
            f'DOTCLI_CURRENT_HOST="${{DOTCLI_CURRENT_HOST:-{quoted_host}}}"',
            f'DOTCLI_CURRENT_CONTEXT="${{DOTCLI_CURRENT_CONTEXT:-{quoted_context}}}"',
            "export DOTCLI_CURRENT_HOST DOTCLI_CURRENT_CONTEXT",
            '_dotcli_current="${XDG_CONFIG_HOME:-$HOME/.config}/dotcli/generated/zsh/current.zsh"',
            'if [[ -r "$_dotcli_current" && -z "${DOTCLI_CURRENT_ZSH_SOURCED:-}" ]]; then',
            "  typeset -gx DOTCLI_CURRENT_ZSH_SOURCED=1",
            '  source "$_dotcli_current"',
            "fi",
            "unset _dotcli_current",
            "",
        ]
    )


def generate_sourcing_sh(dotfiles_dir, host, files, dry_run=False):
    """Generate a release-sealed bootstrap that delegates to current.zsh."""
    sourcing_dir_path = Path(dotfiles_dir) / validate_host_id(host, "host")
    sourcing_file_path = sourcing_file(sourcing_dir_path)
    content = _release_bootstrap_sourcing_sh(host)

    if dry_run:
        _legacy_stdout(f"Would write sourcing file to {sourcing_file_path}")
        _legacy_stdout(content)
        return

    with FilesystemTransaction([sourcing_file_path]) as transaction:
        atomic_write_text(sourcing_file_path, content)
        transaction.commit()


def deep_merge(base: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {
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


def _merge_scanned_mappings_by_host(
    hosts: list[str], scans_by_host: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    """Union scanned mappings while preserving per-host common applicability."""
    merged: dict[str, Any] = {"common": {}, "hosts": {}}
    common_keys = sorted(
        {
            key
            for scan in scans_by_host.values()
            for key in (scan.get("common", {}) or {})
        }
    )
    for key in common_keys:
        present_hosts = [
            host
            for host in hosts
            if key in (scans_by_host.get(host, {}).get("common", {}) or {})
        ]
        if not present_hosts:
            continue
        first_host = present_hosts[0]
        entry = dict(scans_by_host[first_host]["common"][key])
        ignored = set(entry.get("ignore_hosts", []) or [])
        ignored.update(host for host in hosts if host not in present_hosts)
        if ignored:
            entry["ignore_hosts"] = sorted(ignored)
        merged["common"][key] = entry

    for host in hosts:
        host_scan = scans_by_host.get(host, {})
        merged["hosts"][host] = dict((host_scan.get("hosts", {}) or {}).get(host, {}))
    return merged


def _preserve_disabled_host_fragments(
    config: dict[str, Any],
    existing_config: dict[str, Any],
    hosts_metadata: dict[str, Any],
    enabled_hosts: list[str],
) -> None:
    """Keep disabled host fragments instead of deleting them during generation."""
    existing_hosts = existing_config.get("hosts", {})
    if not isinstance(existing_hosts, dict):
        return
    enabled = set(enabled_hosts)
    for host_name, host_config in sorted(existing_hosts.items()):
        if host_name in enabled or not isinstance(host_config, dict):
            continue
        metadata = hosts_metadata.get(host_name, {})
        disabled_by_manifest = (
            isinstance(metadata, dict) and metadata.get("enabled") is False
        )
        disabled_by_fragment = host_config.get("enabled") is False
        if not disabled_by_manifest and not disabled_by_fragment:
            continue
        preserved = dict(host_config)
        if isinstance(metadata, dict):
            preserved.update(
                {
                    key: value
                    for key, value in metadata.items()
                    if key in HOST_METADATA_KEYS
                }
            )
        preserved.setdefault("enabled", False)
        preserved.setdefault(
            "files",
            (
                host_config.get("files", {})
                if isinstance(host_config.get("files"), dict)
                else {}
            ),
        )
        config["hosts"][host_name] = preserved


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


def _generated_cleanup_paths(root: Path) -> list[Path]:
    """Identify only recognized generated shell leaves, not arbitrary siblings."""
    if root.is_symlink():
        raise ValueError(f"Refusing symlinked generated root: {root}")
    if not root.exists():
        return []
    directories = [root]
    hosts = root / "hosts"
    if hosts.is_dir() and not hosts.is_symlink():
        directories.extend(
            path for path in hosts.iterdir() if path.is_dir() and not path.is_symlink()
        )
    from .deployment_plan import _observe

    targets = []
    for directory in directories:
        for path in directory.iterdir():
            if path.is_symlink() or not path.is_file():
                continue
            if path.name != "zshrc" and path.suffix != ".zsh":
                continue
            observed = _observe(path, "header")
            if (
                observed.kind == "file"
                and (observed.content or b"").rstrip(b"\r\n")
                == b"# Generated by dotcli. Do not edit."
            ):
                targets.append(path)
    return targets


def _clear_generated_shell(root: Path) -> None:
    targets = _generated_cleanup_paths(root)
    with FilesystemTransaction(targets) as transaction:
        for path in targets:
            transaction_unlink(path)
        transaction.commit()


def _generate_impl(args, *, apply_targets: bool = False) -> dict[str, Any]:
    """One durable native journal for all live builder stages.

    CLI admission already owns the shared execution lease. Library callers
    still receive native resource reservations and the same revision guards.
    Inspection never creates a journal.
    """
    from .config_revisions import configuration_revision_scope

    with configuration_revision_scope():
        if getattr(args, "dry_run", False):
            from .execution_coordinator import inspection_scope

            with inspection_scope():
                return _generate_stages(args, apply_targets=apply_targets)
        with FilesystemTransaction([], collect_nested=True) as transaction:
            result = _generate_stages(args, apply_targets=apply_targets)
            transaction.commit()
        if result["generated"]:
            _legacy_stdout("Apply complete" if apply_targets else "Generate complete")
        return result


def _generate_stages(args, *, apply_targets: bool = False) -> dict[str, Any]:
    from .symlinks import create_symlinks
    from .zsh import render_zsh, startup_doctor

    dotfiles_dir = runtime_path("dotfiles", DOTFILES_DIR)
    dry_run = bool(getattr(args, "dry_run", False))
    hosts = get_hosts(read_only=True, dotfiles_dir=dotfiles_dir)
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
    refresh = bool(
        getattr(args, "refresh", False) or getattr(args, "delete_generated", False)
    )
    # A cache absent before legacy migration is conservatively regenerated. The
    # plan is persisted before any live preparation/migration can write.
    generate = (
        dry_run
        or refresh
        or should_build_for_hosts(args, dotfiles_dir, hosts, state_file_path)
    )

    def prepare():
        from .runtime_context import current_runtime
        from .state_storage import context_directory

        if get_hosts(read_only=False, dotfiles_dir=dotfiles_dir) != hosts:
            raise ValueError("Enabled hosts changed after planning generation.")
        active = current_runtime()
        if active is None:
            migrate_legacy_builder_state(state_file_path)
        else:
            context_directory(active, "builder", create=True)

    def apply_links():
        result = execute_unit(
            "local",
            lambda: create_symlinks(
                host=current_host,
                all_hosts=False,
                dry_run=False,
                verbose=getattr(args, "verbose", False),
                quiet=getattr(args, "quiet", False),
                force=getattr(args, "force", False),
            ),
            succeeded=lambda value: value.ok,
        )
        if not result.ok:
            raise ExternalServiceError(
                result.summary or "Symlink reconciliation failed"
            )

    def inspect_startup():
        for issue in startup_doctor(current_host):
            _legacy_stdout(f"apply doctor: {issue}")

    if not dry_run:
        # Prepare, manifest transaction, each sourcing output, render, optional
        # symlink reconciliation + doctor, and final builder-state persistence.
        count = 1 + (4 + len(target_hosts) if generate else 0)
        if apply_targets:
            count += 2
        declare_plan(("local", count))
        local_unit(prepare)
        if not generate:
            _legacy_stdout("Generation skipped: No changes detected")
            # Applying is not synonymous with generating: links can drift while
            # the builder cache remains healthy.
            if apply_targets:
                apply_links()
                local_unit(inspect_startup)
            return {"host": current_host, "generated": False, "applied": apply_targets}
        backup_files(dotfiles_dir, False)

    def plan_configuration():
        scans_by_host: dict[str, dict[str, Any]] = {}
        for host in hosts:
            scans_by_host[host] = scan_files(dotfiles_dir, host, read_only=True)
        all_scanned_mappings = _merge_scanned_mappings_by_host(hosts, scans_by_host)

        config_file_path = _config_path(Path(dotfiles_dir))
        existing_config: dict[str, Any] = {}
        # Malformed configuration remains a hard input failure.
        existing_config = _load_dotclirc_config(
            read_only=True, dotfiles_dir=dotfiles_dir
        )

        hosts_metadata = _load_hosts_config(read_only=True, dotfiles_dir=dotfiles_dir)
        new_config = {"common": {}, "hosts": {}}
        for host_name in hosts:
            host_config = generate_dotsyncrc(
                dotfiles_dir, all_scanned_mappings, host_name, existing_config
            )
            if not new_config["common"]:
                new_config["common"] = host_config.get("common", {})
            new_config["hosts"][host_name] = host_config["hosts"][host_name]
        _preserve_disabled_host_fragments(
            new_config, existing_config, hosts_metadata, hosts
        )

        return all_scanned_mappings, config_file_path, new_config

    all_scanned_mappings, config_file_path, new_config = (
        plan_configuration() if dry_run else local_unit(plan_configuration)
    )

    if getattr(args, "dry_run", False):
        _legacy_stdout(
            f"Would write split dotclirc fragments under {dotclirc_dir(config_file_path)}"
        )
        dump_yaml_to_stream(new_config, sys.stdout)
    else:
        return _publish_generation(
            args,
            dotfiles_dir,
            hosts,
            target_hosts,
            current_host,
            all_scanned_mappings,
            config_file_path,
            new_config,
            state_file_path,
            apply_targets=apply_targets,
            apply_links=apply_links,
            inspect_startup=inspect_startup,
        )

    for host in target_hosts:
        flat_files: dict[str, Any] = {}
        flat_files.update(all_scanned_mappings.get("common", {}))
        flat_files.update(all_scanned_mappings.get("hosts", {}).get(host, {}))
        if dry_run:
            generate_sourcing_sh(dotfiles_dir, host, flat_files, True)
        else:
            local_unit(generate_sourcing_sh, dotfiles_dir, host, flat_files, False)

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
            _load_hosts_config(read_only=True, dotfiles_dir=dotfiles_dir)
        )
        zsh_module._load_dotclirc = lambda: dict(
            _load_dotclirc_config(read_only=True, dotfiles_dir=dotfiles_dir)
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
    _legacy_stdout("Would apply" if apply_targets else "Would generate")
    return {"host": current_host, "generated": True, "applied": apply_targets}


def _publish_generation(
    args,
    dotfiles_dir,
    hosts,
    target_hosts,
    current_host,
    all_scanned_mappings,
    config_file_path,
    new_config,
    state_file_path,
    *,
    apply_targets,
    apply_links,
    inspect_startup,
):
    from .config_revisions import verify_configuration_snapshot
    from .generation_preconditions import GenerationPreconditions, builder_render_scope
    from .services.dotclirc import fragment_mutation_paths
    from .zsh import render_zsh

    # Recheck the same read-only scanner, rather than regenerating from a
    # different input set after starting publication. Legacy migrations still
    # use their native transactions and are collected by the outer journal.
    def verify_scan():
        scans = {host: scan_files(dotfiles_dir, host, read_only=True) for host in hosts}
        if _merge_scanned_mappings_by_host(hosts, scans) != all_scanned_mappings:
            raise ValueError("Builder inputs changed after planning")
        verify_configuration_snapshot()

    verify_scan()
    _load_ignore_config(dotfiles_dir, read_only=False)
    _load_dotclirc_config(read_only=False, dotfiles_dir=dotfiles_dir)
    targets = fragment_mutation_paths(new_config, config_file_path)
    sourcing_targets = [
        sourcing_file(_host_path(Path(dotfiles_dir), host)) for host in target_hosts
    ]
    targets.extend(sourcing_targets)
    targets.append(state_file_path)
    cleanup = (
        _generated_cleanup_paths(generated_shell_dir())
        if getattr(args, "delete_generated", False)
        else []
    )
    targets.extend(cleanup)
    plan = GenerationPreconditions(targets, generated=cleanup)
    with plan.transaction() as transaction:
        verify_scan()
        for path in cleanup:
            transaction_unlink(path)
        local_unit(save_dotclirc, new_config, config_file_path)
        for host in target_hosts:
            flat_files = dict(all_scanned_mappings.get("common", {}))
            flat_files.update(all_scanned_mappings.get("hosts", {}).get(host, {}))
            local_unit(generate_sourcing_sh, dotfiles_dir, host, flat_files, False)
        with builder_render_scope():
            local_unit(render_zsh, current_host, dry_run=False)
        # Apply keeps using the existing reconciliation authority. Its own
        # nested transactions join this journal; M24 supplies the new executor.
        verify_scan()
        state = _expected_builder_state(Path(dotfiles_dir), hosts)
        verify_scan()
        if apply_targets:
            apply_links()
            local_unit(inspect_startup)

        def save_state():
            # Existing apply may intentionally normalize executable modes.
            # Bind the content-based cache before applying, then refuse any
            # unexpected change to its inputs or generated output. Native
            # transaction commit verifies its own mode-change postimages.
            if _expected_builder_state(Path(dotfiles_dir), hosts) != state:
                raise ValueError("Builder state changed after generation")
            verify_configuration_snapshot()
            _save_builder_state(state_file_path, state)
            verify_configuration_snapshot()

        local_unit(save_state)
        transaction.commit()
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
