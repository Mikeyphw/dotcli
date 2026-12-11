from __future__ import annotations

import os
import re
import shlex as _shlex
import stat
import uuid
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotcli.completion_kinds import COMPLETION_KINDS
from dotcli.runtime_context import runtime_path

from . import completion_manager as completions
from .asset_transactions import (
    FilesystemTransaction,
    PathSnapshot,
    ensure_transaction_directory,
    mark_mutation_conflict,
    transaction_move,
    transaction_roots,
    transaction_unlink,
    verify_mutation_parent,
)
from .cancellation import run_cancellable
from .capabilities import manifest_capability_drift, missing_capabilities
from .completion_manager import (
    add_completion,
    edit_completion_targets,
    find_completion_for_binary,
    remove_completion,
)
from .completion_manager import (
    completion_inventory as _completion_inventory,
)
from .completion_manager import (
    completion_rows as managed_completion_rows,
)
from .completion_manager import (
    generate_completion as generate_managed_completion,
)
from .completion_manager import (
    move_completion as _move_completion,
)
from .completion_manager import (
    relink_completion as _relink_completion,
)
from .completion_manager import (
    rename_completion as _rename_completion,
)
from .completion_manager import (
    set_completion_enabled as _set_completion_enabled,
)
from .config_io import atomic_write_text, dump_yaml, load_yaml
from .config_revisions import configuration_exists
from .config_validation import format_config_error, validate_binaries_config
from .errors import ManifestValueError
from .filesystem_integrity import (
    BoundDirectory,
    PublicationConflict,
    publish_file,
    publish_symlink,
)
from .host_resolution import get_host
from .invariants import (
    confined_path,
    safe_relative_path,
    validate_host_id,
    validate_name_component,
)
from .paths import DOTCLI_DIR, DOTFILES_DIR, backup_dir, binaries_file
from .paths import HOME_DIR as _HOME_DIR

# Preserve established module-level imports for existing callers.
HOME_DIR = _HOME_DIR
completion_inventory = _completion_inventory
move_completion = _move_completion
relink_completion = _relink_completion
rename_completion = _rename_completion
set_completion_enabled = _set_completion_enabled
shlex = _shlex


# Keep the historical public alias used by callers.
completion_asset_doctor = completions.completion_doctor

DEFAULT_INTERPRETERS = [
    "bash",
    "python3",
    "python",
    "zsh",
    "sh",
    "php",
    "node",
    "ruby",
]
DEFAULT_COMPLETION_KINDS = list(COMPLETION_KINDS)
IGNORED_BIN_SUFFIXES = {".md", ".markdown", ".txt"}


def _empty_binaries_manifest() -> dict[str, Any]:
    return {"binaries": {}}


def _default_binaries_manifest_path() -> Path:
    return Path(binaries_file())


def load_binaries_manifest(path: Path | None = None) -> dict[str, Any]:
    manifest_path = path or _default_binaries_manifest_path()
    if not configuration_exists(manifest_path):
        return _empty_binaries_manifest()
    try:
        data = load_yaml(manifest_path)
        validate_binaries_config(data, manifest_path)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        raise ValueError(format_config_error(exc, manifest_path)) from exc
    return dict(data) if isinstance(data, dict) else _empty_binaries_manifest()


def save_binaries_manifest(data: dict[str, Any], path: Path | None = None) -> None:
    manifest_path = path or _default_binaries_manifest_path()
    validate_binaries_config(data, manifest_path)
    dump_yaml(manifest_path, data)


def _timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _binary_root(scope: str, host: str | None = None) -> Path:
    if scope == "common":
        return runtime_path("dotfiles", DOTFILES_DIR) / "common" / "bin"
    if not host:
        raise ValueError("host scope requires a host name")
    return runtime_path("dotfiles", DOTFILES_DIR) / validate_host_id(host) / "bin"


def _completion_root(scope: str, host: str | None = None) -> Path:
    if scope == "common":
        return runtime_path("dotfiles", DOTFILES_DIR) / "common" / "completions"
    if not host:
        raise ValueError("host scope requires a host name")
    return (
        runtime_path("dotfiles", DOTFILES_DIR) / validate_host_id(host) / "completions"
    )


def _completion_file_name(target_name: str, kind: str = "zsh") -> str:
    base = f"_{target_name}"
    if kind == "zsh":
        return base
    return f"{base}.{kind}"


def _entry_name_sort_key(item: tuple[str, dict[str, Any]]) -> tuple[str, str]:
    name, entry = item
    scope = str(entry.get("scope", "common"))
    host = str(entry.get("host", ""))
    return (scope, host, name)


def _asset_kind(entry: dict[str, Any]) -> str:
    return str(entry.get("asset_kind", "binary") or "binary")


def _infer_interpreter(source_path: Path) -> str:
    if not source_path.exists():
        if source_path.suffix == ".py":
            return "python3"
        if source_path.suffix == ".zsh":
            return "zsh"
        if source_path.suffix == ".sh":
            return "bash"
        if source_path.suffix == ".php":
            return "php"
        return ""
    try:
        with source_path.open("r", encoding="utf-8", errors="ignore") as handle:
            first_line = handle.readline().strip()
    except OSError:
        return ""
    if first_line.startswith("#!"):
        return first_line[2:].strip()
    return ""


def _infer_language(
    source_path: Path | None,
    interpreter: str = "",
    *,
    completion_kind: str | None = None,
) -> str:
    if completion_kind:
        return completion_kind
    normalized_interpreter = interpreter.lower()
    if "python" in normalized_interpreter:
        return "python"
    if "zsh" in normalized_interpreter:
        return "zsh"
    if (
        "bash" in normalized_interpreter
        or normalized_interpreter.endswith("/sh")
        or normalized_interpreter == "sh"
    ):
        return "bash"
    if "php" in normalized_interpreter:
        return "php"
    if "ruby" in normalized_interpreter:
        return "ruby"
    if "node" in normalized_interpreter or "javascript" in normalized_interpreter:
        return "javascript"
    if source_path is None:
        return "unknown"
    suffix = source_path.suffix.lower()
    if suffix == ".py":
        return "python"
    if suffix in {".sh", ".bash"}:
        return "bash"
    if suffix == ".zsh":
        return "zsh"
    if suffix == ".php":
        return "php"
    if suffix in {".md", ".markdown"}:
        return "markdown"
    if suffix == ".rb":
        return "ruby"
    return "unknown"


def _is_ignored_non_binary(path: Path) -> bool:
    return path.suffix.lower() in IGNORED_BIN_SUFFIXES


def _git_status_for_paths(paths: list[Path]) -> str:
    relative_paths = []
    for path in paths:
        try:
            relative_paths.append(
                str(path.relative_to(runtime_path("repository", DOTCLI_DIR)))
            )
        except ValueError:
            continue
    if not relative_paths:
        return "unknown"
    result = run_cancellable(
        ["git", "status", "--short", "--", *relative_paths],
        mutating=False,
        cwd=runtime_path("repository", DOTCLI_DIR),
        text=True,
        capture_output=True,
        check=False,
    )
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    return "clean" if not lines else "; ".join(lines)


def _resolve_entry_path(entry: dict[str, Any]) -> Path:
    if _asset_kind(entry) == "completion_only":
        raise ValueError("completion_only entries do not have a source_path")
    source_path = str(entry.get("source_path", "")).strip()
    if not source_path:
        raise ValueError("entry is missing source_path")
    relative = safe_relative_path(source_path, "binary source_path")
    base = Path(runtime_path("dotfiles", DOTFILES_DIR)).resolve(strict=False)
    candidate = base / relative
    # Resolve the parent to reject symlink-directory escapes while intentionally
    # preserving the final component itself. Binary assets may legitimately be
    # symlinks and backup/restore must operate on the link object, not its target.
    parent = candidate.parent.resolve(strict=False)
    try:
        parent.relative_to(base)
    except ValueError as exc:
        raise ValueError(f"binary source_path resolves outside {base}") from exc
    return parent / candidate.name


def _resolve_completion_path(entry: dict[str, Any]) -> Path | None:
    completion = dict(entry.get("completion", {}) or {})
    path = str(completion.get("path", "")).strip()
    if not path:
        return None
    return confined_path(
        runtime_path("dotfiles", DOTFILES_DIR), path, "binary completion path"
    )


def _scan_completion_candidates(root: Path, target_name: str) -> list[Path]:
    if not root.exists():
        return []
    escaped = re.escape(target_name)
    pattern = re.compile(rf"^_{escaped}(?:\..+)?$")
    return sorted(
        path for path in root.iterdir() if path.is_file() and pattern.match(path.name)
    )


def _default_entry(
    name: str,
    *,
    scope: str = "common",
    host: str | None = None,
    description: str = "",
    kind: str = "script",
    interpreter: str = "",
    with_completion: bool = False,
    completion_kind: str = "zsh",
    generated_by: str = "",
    tags: list[str] | None = None,
) -> dict[str, Any]:
    host_value = host if scope == "host" else None
    source_rel = (
        Path("common" if scope == "common" else host_value or "") / "bin" / name
    )
    entry: dict[str, Any] = {
        "asset_kind": "binary",
        "enabled": True,
        "scope": scope,
        "source_path": source_rel.as_posix(),
        "target_name": name,
        "description": description,
        "kind": kind,
        "language": _infer_language(source_rel, interpreter),
        "interpreter": interpreter,
        "tags": list(tags or []),
        "backup": {},
    }
    if host_value:
        entry["host"] = host_value
    if with_completion or generated_by:
        completion_rel = (
            Path("common" if scope == "common" else host_value or "")
            / "completions"
            / _completion_file_name(
                name,
                completion_kind,
            )
        )
        entry["completion"] = {
            "enabled": True,
            "path": completion_rel.as_posix(),
            "kind": completion_kind,
            "generated_by": generated_by,
        }
    return entry


def _ensure_target_parent(path: Path) -> None:
    ensure_transaction_directory(path.parent)


def _write_script_template(path: Path, interpreter: str = "") -> None:
    if path.exists():
        return
    if interpreter in {"python", "python3"} or path.suffix == ".py":
        content = '#!/usr/bin/env python3\n\n\ndef main() -> int:\n    return 0\n\n\nif __name__ == "__main__":\n    raise SystemExit(main())\n'
    elif interpreter == "zsh" or path.suffix == ".zsh":
        content = "#!/usr/bin/env zsh\n\n"
    elif interpreter in {"bash", "sh"} or path.suffix == ".sh":
        content = "#!/usr/bin/env bash\n\n"
    elif interpreter == "php" or path.suffix == ".php":
        content = "#!/usr/bin/env php\n<?php\n"
    else:
        content = "#!/usr/bin/env bash\n\n"
    atomic_write_text(path, content, create_only=True, new_mode=0o666, add_execute=True)


def _write_completion_stub(path: Path, command_name: str) -> None:
    if path.exists():
        return
    _ensure_target_parent(path)
    atomic_write_text(
        path,
        "\n".join(
            [
                f"#compdef {command_name}",
                "",
                f"_{command_name}() {{",
                "  _arguments '*:args:_files'",
                "}",
                "",
                f'_{command_name} "$@"',
                "",
            ]
        ),
        create_only=True,
        new_mode=0o666,
    )


def _completion_status(
    name: str,
    entry: dict[str, Any],
    binary_path: Path,
    *,
    paired: dict[str, Any] | None = None,
) -> tuple[str, Path | None]:
    target_name = str(entry.get("target_name") or binary_path.name)
    scope = str(entry.get("scope", "common"))
    host = str(entry.get("host", "") or "")
    if paired is None:
        paired = find_completion_for_binary(
            name,
            target_name=target_name,
            scope=scope,
            host=host or None,
        )
    default_root = _completion_root(scope, host or None)
    candidates = _scan_completion_candidates(default_root, target_name)
    if paired:
        completion_path = paired["path"]
        if completion_path.exists():
            if paired.get("generated_by"):
                return "generated", completion_path
            return "matched", completion_path
        return "missing", completion_path
    if candidates:
        return "orphaned", candidates[0]
    return "missing", None


def _completion_index(
    rows: list[dict[str, Any]],
) -> tuple[
    dict[tuple[str, str, str], dict[str, Any]],
    dict[tuple[str, str, str], dict[str, Any]],
]:
    by_binary: dict[tuple[str, str, str], dict[str, Any]] = {}
    by_target: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in rows:
        scope = str(row.get("scope", "common"))
        host = str(row.get("host", "") or "")
        binary = str(row.get("binary", "") or "")
        target = str(row.get("target_name", "") or "")
        if binary:
            by_binary.setdefault((scope, host, binary), row)
        if target:
            by_target.setdefault((scope, host, target), row)
    return by_binary, by_target


def _indexed_completion_for_binary(
    name: str,
    *,
    target_name: str,
    scope: str,
    host: str,
    completion_index: (
        tuple[
            dict[tuple[str, str, str], dict[str, Any]],
            dict[tuple[str, str, str], dict[str, Any]],
        ]
        | None
    ),
) -> dict[str, Any] | None:
    if completion_index is None:
        return find_completion_for_binary(
            name,
            target_name=target_name,
            scope=scope,
            host=host or None,
        )
    by_binary, by_target = completion_index
    return by_binary.get((scope, host, name)) or by_target.get(
        (scope, host, target_name)
    )


def _completion_only_row(
    name: str, entry: dict[str, Any], *, include_git_status: bool = False
) -> dict[str, Any]:
    completion = dict(entry.get("completion", {}) or {})
    completion_path = _resolve_completion_path(entry)
    backup = dict(entry.get("backup", {}) or {})
    return {
        "name": name,
        "asset_kind": "completion_only",
        "enabled": bool(entry.get("enabled", True)),
        "scope": str(entry.get("scope", "common")),
        "host": str(entry.get("host", "") or ""),
        "source_path": "",
        "path": None,
        "target_name": str(entry.get("target_name", name)),
        "description": str(entry.get("description", "") or ""),
        "kind": "completion",
        "language": str(
            entry.get("language", "")
            or _infer_language(
                None, completion_kind=str(completion.get("kind") or "zsh")
            )
        ),
        "interpreter": "",
        "executable": False,
        "exists": completion_path.exists() if completion_path is not None else False,
        "completion_enabled": bool(completion.get("enabled", False)),
        "completion_path": completion_path,
        "completion_status": (
            "matched" if completion_path and completion_path.exists() else "missing"
        ),
        "backup_local": str(backup.get("local", "")),
        "backup_git_safety_ref": str(backup.get("git_safety_ref", "")),
        "git_status": (
            _git_status_for_paths([completion_path] if completion_path else [])
            if include_git_status
            else ""
        ),
        "tags": list(entry.get("tags", []) or []),
        "aliases": list(entry.get("aliases", []) or []),
        "entry": deepcopy(entry),
    }


def _backup_root_for_name(name: str) -> Path:
    return backup_dir("bin") / name


def _lexists(path: Path) -> bool:
    return path.is_symlink() or path.exists()


def _entry_source_key(entry: dict[str, Any]) -> str:
    if _asset_kind(entry) == "completion_only":
        return ""
    return str(entry.get("source_path", "") or "").strip()


def _binary_source_owners(
    data: dict[str, Any], source_key: str, *, excluding: str | None = None
) -> list[str]:
    if not source_key:
        return []
    owners: list[str] = []
    for candidate_name, candidate in (data.get("binaries", {}) or {}).items():
        if excluding is not None and candidate_name == excluding:
            continue
        if not isinstance(candidate, dict):
            continue
        if _entry_source_key(candidate) == source_key:
            owners.append(str(candidate_name))
    return sorted(owners)


def _assert_exclusive_binary_source(
    data: dict[str, Any], name: str, entry: dict[str, Any], operation: str
) -> None:
    source_key = _entry_source_key(entry)
    owners = _binary_source_owners(data, source_key, excluding=name)
    if owners:
        joined = ", ".join(owners)
        raise ValueError(
            f"Cannot {operation} binary '{name}' because source_path "
            f"'{source_key}' is also owned by: {joined}"
        )


def _preflight_binary_sources(data: dict[str, Any]) -> None:
    for entry in (data.get("binaries", {}) or {}).values():
        if not isinstance(entry, dict):
            continue
        source_key = _entry_source_key(entry)
        if source_key:
            safe_relative_path(source_key, "binary source_path")


def _save_binaries_manifest_transactional(
    data: dict[str, Any], paths: list[Path] | None = None
) -> None:
    _preflight_binary_sources(data)
    roots = transaction_roots([_default_binaries_manifest_path(), *(paths or [])])
    with FilesystemTransaction(roots) as transaction:
        save_binaries_manifest(data)
        transaction.commit()


def _publish_snapshot(
    snapshot: PathSnapshot, destination: Path, *, create_only=False
) -> None:
    witness = verify_mutation_parent(destination)
    if snapshot.metadata is None:
        raise ValueError(f"Missing backup metadata: {destination}")
    try:
        if snapshot.kind == "file":

            def write(fd: int) -> None:
                with os.fdopen(os.dup(fd), "wb") as stream:
                    stream.write(snapshot.data)

            publish_file(
                destination,
                write,
                metadata=snapshot.metadata,
                restore_times=True,
                restore=True,
                witness=witness,
                create_only=create_only,
            )
        elif snapshot.kind == "symlink":
            publish_symlink(
                destination,
                snapshot.link_target,
                snapshot.metadata,
                witness,
                create_only=create_only,
            )
        else:
            raise ValueError(f"Unsupported backup object: {destination}")
    except PublicationConflict as exc:
        mark_mutation_conflict(exc.path)
        raise
    observed = PathSnapshot.capture(destination, move_only=True)
    if (observed.kind, observed.data, observed.link_target, observed.metadata) != (
        snapshot.kind,
        snapshot.data,
        snapshot.link_target,
        snapshot.metadata,
    ):
        raise OSError(f"Backup readback differs: {destination}")


def _safe_copy(path: Path, destination: Path) -> None:
    snapshot = PathSnapshot.capture(path, move_only=True)
    if snapshot.kind != "absent":
        _publish_snapshot(snapshot, destination, create_only=True)


def _asset_descriptor(path: Path) -> dict[str, Any]:
    if path.is_symlink():
        return {
            "kind": "symlink",
            "link_target": os.readlink(path),
            "mode": stat.S_IMODE(path.lstat().st_mode),
        }
    if not path.exists():
        return {"kind": "absent"}
    if not path.is_file():
        raise ValueError(f"Unsupported binary/completion asset type: {path}")
    return {
        "kind": "file",
        "mode": stat.S_IMODE(path.stat().st_mode),
    }


def _backup_asset(path: Path, destination: Path) -> dict[str, Any]:
    descriptor = _asset_descriptor(path)
    if descriptor["kind"] != "absent":
        _safe_copy(path, destination)
    return descriptor


def _restore_asset(
    destination: Path, backup_payload: Path, descriptor: dict[str, Any]
) -> None:
    kind = str(descriptor.get("kind", ""))
    witness = verify_mutation_parent(destination)
    if kind == "absent":
        if _lexists(destination):
            with BoundDirectory(witness) as parent:
                parent.remove(destination.name)
        return
    snapshot = PathSnapshot.capture(backup_payload, move_only=True)
    if snapshot.kind != kind or snapshot.metadata is None:
        raise ValueError(f"Backup payload type differs: {backup_payload}")
    if kind == "symlink":
        if snapshot.link_target != descriptor.get("link_target"):
            raise ValueError("Backup symlink payload differs from metadata")
    elif kind != "file":
        raise ValueError(f"Unsupported backup asset kind: {kind or '<missing>'}")
    # Legacy backups record mode separately; their original timestamps and
    # ownership cannot be inferred beyond the existing payload metadata.
    mode = int(descriptor.get("mode", snapshot.mode))
    if not 0 <= mode <= 0o7777:
        raise ValueError("Invalid backup mode")
    snapshot = replace(
        snapshot, mode=mode, metadata=replace(snapshot.metadata, mode=mode)
    )
    _publish_snapshot(snapshot, destination)


def _new_backup_path(name: str) -> tuple[str, Path]:
    root = _backup_root_for_name(name)
    root.mkdir(parents=True, exist_ok=True)
    for _ in range(20):
        backup_id = (
            datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
            + "-"
            + uuid.uuid4().hex[:12]
        )
        backup_path = root / backup_id
        try:
            backup_path.mkdir(parents=False, exist_ok=False)
        except FileExistsError:
            continue
        return backup_id, backup_path
    raise RuntimeError(f"Unable to allocate a unique backup directory for '{name}'")


def _repo_is_clean() -> bool:
    result = run_cancellable(
        ["git", "status", "--porcelain"],
        mutating=False,
        cwd=runtime_path("repository", DOTCLI_DIR),
        text=True,
        capture_output=True,
        check=False,
    )
    return not result.stdout.strip()


def _create_git_safety_branch(name: str) -> str:
    if not _repo_is_clean():
        raise ValueError(
            "git worktree is dirty; commit or stash changes before destructive bin operations"
        )
    branch_name = f"bin-backup/{name}-{_timestamp().lower()}-{uuid.uuid4().hex[:8]}"
    run_cancellable(
        ["git", "branch", branch_name, "HEAD"],
        step="git safety branch",
        cwd=runtime_path("repository", DOTCLI_DIR),
        check=True,
    )
    return branch_name


def _copy_manifest_snapshot(backup_path: Path) -> None:
    binaries_path = _default_binaries_manifest_path()
    completions_path = Path(completions.completions_file())
    if binaries_path.exists():
        _safe_copy(binaries_path, backup_path / "binaries.yaml")
    if completions_path.exists():
        _safe_copy(completions_path, backup_path / "completions.yaml")


def backup_binary(name: str, *, include_git_safety: bool = False) -> dict[str, Any]:
    binaries_data = load_binaries_manifest()
    entry = deepcopy(binaries_data.setdefault("binaries", {}).get(name))
    if not isinstance(entry, dict):
        raise ManifestValueError(f"Binary '{name}' not found")
    completion_name = str(entry.get("completion_name", "") or "")
    completions_data = completions.load_completions_manifest()
    completion_entry = (
        deepcopy(completions_data.setdefault("completions", {}).get(completion_name))
        if completion_name
        else None
    )
    if completion_name and not isinstance(completion_entry, dict):
        raise ValueError(
            f"Binary '{name}' references missing completion '{completion_name}'"
        )

    backup_id, backup_path = _new_backup_path(name)
    binary_path = (
        None if _asset_kind(entry) == "completion_only" else _resolve_entry_path(entry)
    )
    completion_path = (
        completions._resolve_entry_path(completion_entry)
        if isinstance(completion_entry, dict)
        else None
    )
    binary_descriptor = (
        {"kind": "absent"}
        if binary_path is None
        else _backup_asset(binary_path, backup_path / "assets" / "binary")
    )
    completion_descriptor = (
        {"kind": "absent"}
        if completion_path is None
        else _backup_asset(completion_path, backup_path / "assets" / "completion")
    )
    _copy_manifest_snapshot(backup_path)
    metadata: dict[str, Any] = {
        "backup_version": 2,
        "backup_id": backup_id,
        "name": name,
        "timestamp": _timestamp(),
        "binary_entry": entry,
        "completion_name": completion_name,
        "completion_entry": completion_entry or {},
        "binary_asset": binary_descriptor,
        "completion_asset": completion_descriptor,
    }
    if include_git_safety:
        metadata["git_safety_ref"] = _create_git_safety_branch(name)
    dump_yaml(backup_path / "metadata.yaml", metadata)

    # Reload after writing the backup so the newly recorded backup metadata can never
    # be discarded later by a stale pre-backup manifest object.
    current = load_binaries_manifest()
    manifest_entry = current.setdefault("binaries", {}).get(name)
    if isinstance(manifest_entry, dict):
        manifest_entry.setdefault("backup", {})
        manifest_entry["backup"]["local"] = str(backup_path)
        if metadata.get("git_safety_ref"):
            manifest_entry["backup"]["git_safety_ref"] = metadata["git_safety_ref"]
        save_binaries_manifest(current)
    return {
        "name": name,
        "backup_path": backup_path,
        "git_safety_ref": metadata.get("git_safety_ref", ""),
    }


def _latest_backup(name: str) -> Path | None:
    root = _backup_root_for_name(name)
    if not root.exists():
        return None
    backups = sorted(path for path in root.iterdir() if path.is_dir())
    return backups[-1] if backups else None


def _restore_transaction_paths(
    current_entry: dict[str, Any] | None,
    restored_entry: dict[str, Any],
    current_completions: dict[str, Any],
    restored_completion: dict[str, Any] | None,
) -> list[Path]:
    paths: list[Path] = [
        _default_binaries_manifest_path(),
        Path(completions.completions_file()),
    ]
    for entry in (current_entry, restored_entry):
        if isinstance(entry, dict) and _asset_kind(entry) != "completion_only":
            try:
                paths.append(_resolve_entry_path(entry))
            except ValueError:
                pass
    for entry in current_completions.values():
        if isinstance(entry, dict):
            try:
                paths.append(completions._resolve_entry_path(entry))
            except ValueError:
                pass
    if isinstance(restored_completion, dict):
        paths.append(completions._resolve_entry_path(restored_completion))
    return paths


def restore_binary(name: str, backup_path: Path | None = None) -> dict[str, Any]:
    source_backup = backup_path or _latest_backup(name)
    if source_backup is None or not source_backup.is_dir():
        raise ValueError(f"No backup found for '{name}'")
    metadata_path = source_backup / "metadata.yaml"
    if not metadata_path.is_file():
        raise ValueError(f"Backup metadata is missing for '{name}'")
    metadata = load_yaml(metadata_path)
    if not isinstance(metadata, dict):
        raise ManifestValueError("Backup metadata must be a mapping")
    backup_name = str(metadata.get("name", "") or "")
    if backup_name != name:
        raise ValueError(
            f"Backup belongs to binary '{backup_name or '<unknown>'}', not '{name}'"
        )
    if int(metadata.get("backup_version", 0) or 0) != 2:
        raise ValueError("Unsupported or incomplete binary backup format")

    binaries_snapshot_path = source_backup / "binaries.yaml"
    completions_snapshot_path = source_backup / "completions.yaml"
    if not binaries_snapshot_path.is_file():
        raise ValueError("Backup is missing binaries.yaml")
    binaries_snapshot = load_yaml(binaries_snapshot_path)
    if not isinstance(binaries_snapshot, dict):
        raise ManifestValueError("Backup binaries manifest is invalid")
    restored_entry = deepcopy((binaries_snapshot.get("binaries", {}) or {}).get(name))
    if not isinstance(restored_entry, dict):
        raise ManifestValueError(f"Backup does not contain binary '{name}'")

    completion_name = str(restored_entry.get("completion_name", "") or "")
    restored_completion: dict[str, Any] | None = None
    if completion_name:
        if not completions_snapshot_path.is_file():
            raise ValueError("Backup is missing completions.yaml")
        completion_snapshot = load_yaml(completions_snapshot_path)
        if not isinstance(completion_snapshot, dict):
            raise ValueError("Backup completions manifest is invalid")
        candidate = deepcopy(
            (completion_snapshot.get("completions", {}) or {}).get(completion_name)
        )
        if not isinstance(candidate, dict):
            raise ValueError(f"Backup is missing paired completion '{completion_name}'")
        if str(candidate.get("binary", "") or "") not in {"", name}:
            raise ValueError(
                f"Backup completion '{completion_name}' belongs to another binary"
            )
        candidate["binary"] = name
        restored_completion = candidate

    binary_descriptor = metadata.get("binary_asset")
    completion_descriptor = metadata.get("completion_asset")
    if not isinstance(binary_descriptor, dict) or not isinstance(
        completion_descriptor, dict
    ):
        raise ManifestValueError("Backup asset metadata is incomplete")
    if (
        binary_descriptor.get("kind") == "file"
        and not (source_backup / "assets" / "binary").is_file()
    ):
        raise ValueError("Backup binary payload is missing")
    if (
        completion_name
        and completion_descriptor.get("kind") == "file"
        and not (source_backup / "assets" / "completion").is_file()
    ):
        raise ValueError("Backup completion payload is missing")

    current_binaries = load_binaries_manifest()
    current_entry = deepcopy(current_binaries.setdefault("binaries", {}).get(name))
    current_completions = completions.load_completions_manifest()
    completion_entries = current_completions.setdefault("completions", {})
    transaction_paths = _restore_transaction_paths(
        current_entry if isinstance(current_entry, dict) else None,
        restored_entry,
        completion_entries,
        restored_completion,
    )

    target_binary_path = (
        None
        if _asset_kind(restored_entry) == "completion_only"
        else _resolve_entry_path(restored_entry)
    )
    target_completion_path = (
        completions._resolve_entry_path(restored_completion)
        if restored_completion is not None
        else None
    )
    try:
        with FilesystemTransaction(transaction_paths) as transaction:
            if (
                isinstance(current_entry, dict)
                and _asset_kind(current_entry) != "completion_only"
            ):
                current_path = _resolve_entry_path(current_entry)
                if (
                    target_binary_path is None or current_path != target_binary_path
                ) and (_lexists(current_path)):
                    transaction_unlink(current_path)
            for current_name, current_completion in list(completion_entries.items()):
                if not isinstance(current_completion, dict):
                    continue
                if str(current_completion.get("binary", "") or "") != name:
                    continue
                if current_name == completion_name:
                    continue
                current_path = completions._resolve_entry_path(current_completion)
                if _lexists(current_path):
                    transaction_unlink(current_path)
                completion_entries.pop(current_name, None)

            if target_binary_path is not None:
                _restore_asset(
                    target_binary_path,
                    source_backup / "assets" / "binary",
                    binary_descriptor,
                )
            if restored_completion is not None and target_completion_path is not None:
                _restore_asset(
                    target_completion_path,
                    source_backup / "assets" / "completion",
                    completion_descriptor,
                )
                completion_entries[completion_name] = restored_completion
            else:
                for current_name, current_completion in list(
                    completion_entries.items()
                ):
                    if (
                        isinstance(current_completion, dict)
                        and str(current_completion.get("binary", "") or "") == name
                    ):
                        completion_entries.pop(current_name, None)
                restored_entry.pop("completion_name", None)

            restored_entry.setdefault("backup", {})
            restored_entry["backup"]["local"] = str(source_backup)
            git_ref = str(metadata.get("git_safety_ref", "") or "")
            if git_ref:
                restored_entry["backup"]["git_safety_ref"] = git_ref
            current_binaries["binaries"][name] = restored_entry
            completions.save_completions_manifest(current_completions)
            save_binaries_manifest(current_binaries)
            transaction.commit()
    except Exception:
        completions._invalidate_completion_caches()
        raise
    return {"name": name, "backup_path": source_backup}


def _entry_row(
    name: str,
    entry: dict[str, Any],
    *,
    include_git_status: bool = False,
    completion_index: (
        tuple[
            dict[tuple[str, str, str], dict[str, Any]],
            dict[tuple[str, str, str], dict[str, Any]],
        ]
        | None
    ) = None,
) -> dict[str, Any]:
    if _asset_kind(entry) == "completion_only":
        return _completion_only_row(name, entry, include_git_status=include_git_status)
    binary_path = _resolve_entry_path(entry)
    target_name = str(entry.get("target_name") or binary_path.name)
    scope = str(entry.get("scope", "common"))
    host = str(entry.get("host", "") or "")
    paired = _indexed_completion_for_binary(
        name,
        target_name=target_name,
        scope=scope,
        host=host,
        completion_index=completion_index,
    )
    completion_status, completion_path = _completion_status(
        name, entry, binary_path, paired=paired
    )
    executable = binary_path.exists() and os.access(binary_path, os.X_OK)
    interpreter = str(entry.get("interpreter", "")).strip() or _infer_interpreter(
        binary_path
    )
    backup = dict(entry.get("backup", {}) or {})
    return {
        "name": name,
        "asset_kind": "binary",
        "enabled": bool(entry.get("enabled", True)),
        "scope": str(entry.get("scope", "common")),
        "host": str(entry.get("host", "") or ""),
        "source_path": str(entry.get("source_path", "")),
        "path": binary_path,
        "target_name": target_name,
        "description": str(entry.get("description", "") or ""),
        "kind": str(entry.get("kind", "script") or "script"),
        "language": str(
            entry.get("language", "") or _infer_language(binary_path, interpreter)
        ),
        "interpreter": interpreter,
        "executable": executable,
        "exists": binary_path.exists(),
        "completion_enabled": bool(paired and paired.get("enabled", True)),
        "completion_name": str(
            entry.get("completion_name", "") or (paired["name"] if paired else "")
        ),
        "completion_path": completion_path,
        "completion_status": completion_status,
        "backup_local": str(backup.get("local", "")),
        "backup_git_safety_ref": str(backup.get("git_safety_ref", "")),
        "git_status": (
            _git_status_for_paths(
                [binary_path] + ([completion_path] if completion_path else [])
            )
            if include_git_status
            else ""
        ),
        "tags": list(entry.get("tags", []) or []),
        "aliases": list(entry.get("aliases", []) or []),
        "entry": deepcopy(entry),
    }


def binary_rows(
    *,
    scope: str | None = None,
    host: str | None = None,
    unmanaged: bool = False,
    include_completion_assets: bool = True,
    include_git_status: bool = False,
) -> list[dict[str, Any]]:
    data = load_binaries_manifest()
    completion_index = _completion_index(managed_completion_rows())
    rows = [
        _entry_row(
            name,
            entry,
            include_git_status=include_git_status,
            completion_index=completion_index,
        )
        for name, entry in sorted(
            (data.get("binaries", {}) or {}).items(), key=_entry_name_sort_key
        )
        if isinstance(entry, dict)
    ]
    if scope:
        rows = [row for row in rows if row["scope"] == scope]
    if host:
        rows = [row for row in rows if row["scope"] != "host" or row["host"] == host]
    if not include_completion_assets:
        rows = [row for row in rows if row.get("asset_kind") == "binary"]
    if unmanaged:
        for item in inventory_rows(kind="unmanaged", host=host, scope=scope):
            item_path = item.get("path")
            is_completion = item["kind"] == "orphaned-completion"
            rows.append(
                {
                    "name": item["name"],
                    "asset_kind": "completion_only" if is_completion else "binary",
                    "enabled": False,
                    "scope": item["scope"],
                    "host": item["host"],
                    "source_path": (
                        str(
                            item_path.relative_to(
                                runtime_path("dotfiles", DOTFILES_DIR)
                            )
                        )
                        if item_path
                        else ""
                    ),
                    "path": None if is_completion else item_path,
                    "target_name": item["name"],
                    "description": "",
                    "kind": "unmanaged",
                    "language": (
                        "zsh"
                        if is_completion
                        else _infer_language(
                            item_path,
                            _infer_interpreter(item_path) if item_path else "",
                        )
                    ),
                    "interpreter": (
                        ""
                        if is_completion
                        else (_infer_interpreter(item_path) if item_path else "")
                    ),
                    "executable": bool(
                        item_path
                        and os.access(item_path, os.X_OK)
                        and not is_completion
                    ),
                    "exists": True,
                    "completion_enabled": is_completion,
                    "completion_path": item_path if is_completion else None,
                    "completion_status": "orphaned" if is_completion else "missing",
                    "backup_local": "",
                    "backup_git_safety_ref": "",
                    "git_status": (
                        _git_status_for_paths([item_path]) if item_path else "unknown"
                    ),
                    "tags": [],
                    "aliases": [],
                    "entry": {},
                }
            )
    return rows


def _inventory_managed_paths() -> set[Path]:
    managed: set[Path] = set()
    for row in binary_rows():
        if row["path"] is not None:
            managed.add(row["path"])
        if row["completion_path"] is not None:
            managed.add(row["completion_path"])
    for row in managed_completion_rows():
        managed.add(row["path"])
    return managed


def _all_bin_roots(
    scope: str | None = None, host: str | None = None
) -> list[tuple[str, str | None, Path, Path]]:
    roots: list[tuple[str, str | None, Path, Path]] = []
    if scope in {None, "common"}:
        roots.append(
            ("common", None, _binary_root("common"), _completion_root("common"))
        )
    if scope in {None, "host"}:
        hosts = (
            [host]
            if host
            else [
                path.name
                for path in runtime_path("dotfiles", DOTFILES_DIR).iterdir()
                if path.is_dir() and (path / "bin").exists()
            ]
        )
        for host_name in sorted(set(hosts)):
            if host_name in {"common", "bin"}:
                continue
            roots.append(
                (
                    "host",
                    host_name,
                    _binary_root("host", host_name),
                    _completion_root("host", host_name),
                )
            )
    return roots


def _managed_binary_providers(
    *, host: str | None = None, scope: str | None = None
) -> list[dict[str, Any]]:
    providers: list[dict[str, Any]] = []
    for row in binary_rows(scope=scope, host=host):
        if row.get("asset_kind") != "binary" or not row.get("enabled", True):
            continue
        providers.append(
            {
                "name": str(row.get("target_name") or row["name"]),
                "scope": str(row.get("scope") or "common"),
                "host": str(row.get("host") or ""),
                "path": row.get("path"),
                "provider": "managed",
                "manifest_name": str(row["name"]),
            }
        )
    return providers


def _scan_unmanaged_inventory(
    *, host: str | None = None, scope: str | None = None
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    managed_paths = _inventory_managed_paths()
    rows: list[dict[str, Any]] = []
    providers: list[dict[str, Any]] = []

    for current_scope, current_host, bin_root, completion_root in _all_bin_roots(
        scope=scope, host=host
    ):
        if bin_root.exists():
            for path in sorted(
                (item for item in bin_root.rglob("*") if item.is_file()),
                key=lambda item: item.relative_to(bin_root).as_posix(),
            ):
                if path in managed_paths:
                    continue
                relative_name = path.relative_to(bin_root).as_posix()
                if _is_ignored_non_binary(path):
                    rows.append(
                        {
                            "kind": "ignored-non-binary",
                            "scope": current_scope,
                            "host": current_host or "",
                            "name": relative_name,
                            "path": path,
                            "shadowing": False,
                        }
                    )
                    continue
                row = {
                    "kind": "unmanaged-binary",
                    "scope": current_scope,
                    "host": current_host or "",
                    "name": relative_name,
                    "path": path,
                    "shadowing": False,
                }
                rows.append(row)
                providers.append(
                    {
                        "name": relative_name,
                        "scope": current_scope,
                        "host": current_host or "",
                        "path": path,
                        "provider": "unmanaged",
                        "manifest_name": "",
                    }
                )

        if completion_root.exists():
            for path in sorted(
                (item for item in completion_root.iterdir() if item.is_file()),
                key=lambda item: item.name,
            ):
                if path in managed_paths:
                    continue
                rows.append(
                    {
                        "kind": "orphaned-completion",
                        "scope": current_scope,
                        "host": current_host or "",
                        "name": path.name,
                        "path": path,
                        "shadowing": False,
                    }
                )

    return rows, providers


def _provider_label(provider: dict[str, Any]) -> str:
    scope = provider["scope"]
    host = provider.get("host") or "common"
    source = provider.get("manifest_name") or str(provider.get("path") or "")
    return f"{provider['provider']}:{scope}:{host}:{source}"


def _shadow_rows(providers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_name: dict[str, list[dict[str, Any]]] = {}
    for provider in providers:
        by_name.setdefault(str(provider["name"]), []).append(provider)

    shadows: list[dict[str, Any]] = []
    for name, named in sorted(by_name.items()):
        common = [item for item in named if item["scope"] == "common"]
        host_names = sorted(
            {
                str(item.get("host") or "")
                for item in named
                if item["scope"] == "host" and item.get("host")
            }
        )

        # Multiple common providers coexist for every host, so report the
        # conflict globally even when host-specific providers also exist.
        if len(common) > 1:
            shadows.append(
                {
                    "kind": "shadow-map",
                    "scope": "common",
                    "host": "",
                    "name": name,
                    "path": None,
                    "shadowing": True,
                    "providers": [_provider_label(item) for item in common],
                }
            )

        for host_name in host_names:
            active = common + [
                item
                for item in named
                if item["scope"] == "host" and item.get("host") == host_name
            ]
            if len(active) <= 1:
                continue
            shadows.append(
                {
                    "kind": "shadow-map",
                    "scope": "host",
                    "host": host_name,
                    "name": name,
                    "path": None,
                    "shadowing": True,
                    "providers": [_provider_label(item) for item in active],
                }
            )

    return shadows


def inventory_rows(
    *, kind: str = "all", host: str | None = None, scope: str | None = None
) -> list[dict[str, Any]]:
    rows, unmanaged_providers = _scan_unmanaged_inventory(host=host, scope=scope)
    if kind == "unmanaged":
        return rows
    if kind == "orphaned":
        return [row for row in rows if row["kind"] == "orphaned-completion"]

    providers = _managed_binary_providers(host=host, scope=scope)
    providers.extend(unmanaged_providers)
    shadows = _shadow_rows(providers)

    # Mark concrete unmanaged rows when they participate in an effective-host
    # collision. This keeps existing inventory presentation useful while the
    # shadow-map rows carry complete provider identity.
    shadow_keys = {(row["host"], row["name"]) for row in shadows if row.get("host")}
    common_shadow_names = {
        row["name"]
        for row in shadows
        if row.get("scope") == "common" and not row.get("host")
    }
    for row in rows:
        if row["kind"] != "unmanaged-binary":
            continue
        if row["scope"] == "common":
            row["shadowing"] = row["name"] in common_shadow_names or any(
                name == row["name"] for _, name in shadow_keys
            )
        else:
            row["shadowing"] = (row["host"], row["name"]) in shadow_keys

    if kind == "shadow-map":
        return shadows
    return rows + shadows


def show_binary(name: str) -> dict[str, Any]:
    data = load_binaries_manifest()
    entry = dict((data.get("binaries", {}) or {}).get(name) or {})
    if not entry:
        raise ValueError(f"Binary '{name}' not found")
    return {
        "name": name,
        "entry": entry,
        "row": _entry_row(name, entry, include_git_status=True),
    }


def add_binary(
    name: str,
    *,
    scope: str = "common",
    host: str | None = None,
    description: str = "",
    kind: str = "script",
    interpreter: str = "",
    with_completion: bool = False,
    completion_kind: str = "zsh",
    generated_by: str = "",
    tags: list[str] | None = None,
) -> dict[str, Any]:
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Binary name is required unless --interactive is used")
    name = validate_name_component(name, "binary name")
    if scope == "host" and not host:
        host = get_host()
    data = load_binaries_manifest()
    binaries = data.setdefault("binaries", {})
    if name in binaries:
        raise ValueError(f"Binary '{name}' already exists")
    entry = _default_entry(
        name,
        scope=scope,
        host=host,
        description=description,
        kind=kind,
        interpreter=interpreter,
        with_completion=False,
        completion_kind=completion_kind,
        generated_by="",
        tags=tags,
    )
    binary_path = _resolve_entry_path(entry)
    if _lexists(binary_path):
        raise ValueError(
            f"Binary destination already exists and is unmanaged: {binary_path}"
        )

    completion_name = ""
    completion_path: Path | None = None
    completions_data = completions.load_completions_manifest()
    completion_entry: dict[str, Any] | None = None
    if with_completion or generated_by:
        completion_name = name
        completion_entries = completions_data.setdefault("completions", {})
        if completion_name in completion_entries:
            raise ValueError(f"Completion '{completion_name}' already exists")
        completion_entry = completions._default_entry(
            completion_name,
            target_name=str(entry.get("target_name", name)),
            scope=scope,
            host=host,
            kind=completion_kind,
            description=description,
            tags=list(tags or []),
            generated_by=generated_by,
            binary=name,
            aliases=list(entry.get("aliases", []) or []),
        )
        completion_path = completions._resolve_entry_path(completion_entry)
        if not generated_by and completions._lexists(completion_path):
            raise ValueError(
                f"Completion destination already exists and is unmanaged: {completion_path}"
            )
        entry["completion_name"] = completion_name
        completion_entries[completion_name] = completion_entry
    binaries[name] = entry

    transaction_paths = [
        binary_path,
        _default_binaries_manifest_path(),
        Path(completions.completions_file()),
    ]
    if completion_path is not None:
        transaction_paths.append(completion_path)
    try:
        with FilesystemTransaction(transaction_paths) as transaction:
            _write_script_template(binary_path, interpreter=interpreter)
            if (
                completion_entry is not None
                and completion_path is not None
                and not generated_by
            ):
                completions._write_completion_stub(
                    completion_path,
                    str(entry.get("target_name", name)),
                    aliases=list(entry.get("aliases", []) or []),
                )
            if completion_entry is not None:
                completions.save_completions_manifest(completions_data)
            save_binaries_manifest(data)
            transaction.commit()
    except Exception:
        completions._invalidate_completion_caches()
        raise
    return {
        "name": name,
        "path": binary_path,
        "completion_name": completion_name,
        "completion_path": completion_path,
    }


def add_completion_only(
    name: str,
    *,
    target_name: str,
    completion_path: str,
    scope: str = "common",
    host: str | None = None,
    aliases: list[str] | None = None,
    description: str = "",
    tags: list[str] | None = None,
    completion_kind: str = "zsh",
) -> dict[str, Any]:
    return add_completion(
        name,
        target_name=target_name,
        scope=scope,
        host=host,
        kind=completion_kind,
        description=description,
        tags=tags,
        aliases=aliases,
        source_path=completion_path,
    )


def import_binary(
    path: Path,
    *,
    name: str | None = None,
    description: str = "",
    tags: list[str] | None = None,
) -> dict[str, Any]:
    resolved = path.resolve()
    try:
        relative = resolved.relative_to(runtime_path("dotfiles", DOTFILES_DIR))
    except ValueError as exc:
        raise ValueError("import path must live under DOTFILES_DIR") from exc
    parts = relative.parts
    if len(parts) < 3 or parts[1] != "bin":
        raise ValueError("import path must point to dotfiles/<scope>/bin/<name>")
    if _is_ignored_non_binary(resolved):
        raise ValueError(
            "import path points to a documentation/non-binary file; explicit forcing is not supported in this workflow"
        )
    if parts[0] == "common":
        scope = "common"
        host = None
    else:
        scope = "host"
        host = parts[0]
    entry_name = name or resolved.name
    data = load_binaries_manifest()
    binaries = data.setdefault("binaries", {})
    if entry_name in binaries:
        raise ValueError(f"Binary '{entry_name}' already exists")
    duplicate_owners = _binary_source_owners(data, relative.as_posix())
    if duplicate_owners:
        raise ValueError(
            f"Binary source_path '{relative.as_posix()}' is already owned by: "
            f"{', '.join(duplicate_owners)}"
        )
    entry = _default_entry(
        entry_name,
        scope=scope,
        host=host,
        description=description,
        kind="script",
        interpreter=_infer_interpreter(resolved),
        tags=tags,
    )
    entry["source_path"] = relative.as_posix()
    binaries[entry_name] = entry
    _save_binaries_manifest_transactional(data)
    return {"name": entry_name, "path": resolved}


def _remove_paths(entry: dict[str, Any]) -> dict[str, Path | None]:
    binary_path = (
        None if _asset_kind(entry) == "completion_only" else _resolve_entry_path(entry)
    )
    completion_name = str(entry.get("completion_name", "") or "")
    completion_path = None
    if binary_path is not None and binary_path.exists():
        transaction_unlink(binary_path)
    if completion_name:
        try:
            completion_result = remove_completion(completion_name)
            completion_path = completion_result["path"]
        except ValueError:
            completion_path = None
    return {"binary_path": binary_path, "completion_path": completion_path}


def remove_binary(name: str) -> dict[str, Any]:
    data = load_binaries_manifest()
    binaries = data.setdefault("binaries", {})
    entry = deepcopy(binaries.get(name))
    if not isinstance(entry, dict):
        raise ManifestValueError(f"Binary '{name}' not found")
    source_key = _entry_source_key(entry)
    shared_source_owners = _binary_source_owners(data, source_key, excluding=name)

    # Backup happens after all read-only preflight, and becomes the rollback baseline.
    backup = backup_binary(name, include_git_safety=True)
    data = load_binaries_manifest()
    binaries = data.setdefault("binaries", {})
    entry = deepcopy(binaries.get(name))
    if not isinstance(entry, dict):
        raise ManifestValueError(f"Binary '{name}' disappeared after backup")
    source_key = _entry_source_key(entry)
    shared_source_owners = _binary_source_owners(data, source_key, excluding=name)
    completions_data = completions.load_completions_manifest()
    completion_name = str(entry.get("completion_name", "") or "")
    completion_entry = (
        deepcopy(completions_data.setdefault("completions", {}).get(completion_name))
        if completion_name
        else None
    )
    binary_path = (
        None if _asset_kind(entry) == "completion_only" else _resolve_entry_path(entry)
    )
    completion_path = (
        completions._resolve_entry_path(completion_entry)
        if isinstance(completion_entry, dict)
        else None
    )
    transaction_paths = [
        _default_binaries_manifest_path(),
        Path(completions.completions_file()),
    ]
    if binary_path is not None:
        transaction_paths.append(binary_path)
    if completion_path is not None:
        transaction_paths.append(completion_path)
    try:
        with FilesystemTransaction(transaction_roots(transaction_paths)) as transaction:
            if (
                binary_path is not None
                and not shared_source_owners
                and _lexists(binary_path)
            ):
                transaction_unlink(binary_path)
            if completion_path is not None and completions._lexists(completion_path):
                transaction_unlink(completion_path)
            if completion_name:
                completions_data["completions"].pop(completion_name, None)
            binaries.pop(name, None)
            completions.save_completions_manifest(completions_data)
            save_binaries_manifest(data)
            transaction.commit()
    except Exception:
        completions._invalidate_completion_caches()
        raise
    return {
        "name": name,
        "binary_path": binary_path,
        "completion_path": completion_path,
        "shared_source_owners": shared_source_owners,
        **backup,
    }


def rename_binary(name: str, new_name: str) -> dict[str, Any]:
    name = validate_name_component(name, "binary name")
    new_name = validate_name_component(new_name, "new binary name")
    data = load_binaries_manifest()
    binaries = data.setdefault("binaries", {})
    entry = deepcopy(binaries.get(name))
    if not isinstance(entry, dict):
        raise ManifestValueError(f"Binary '{name}' not found")
    if new_name in binaries:
        raise ValueError(f"Binary '{new_name}' already exists")
    _assert_exclusive_binary_source(data, name, entry, "rename")
    binary_path = _resolve_entry_path(entry)
    new_binary_path = binary_path.with_name(new_name)
    if binary_path != new_binary_path and _lexists(new_binary_path):
        raise ValueError(f"Binary destination already exists: {new_binary_path}")

    completions_data = completions.load_completions_manifest()
    completion_name = str(entry.get("completion_name", "") or "")
    completion_entry = (
        deepcopy(completions_data.setdefault("completions", {}).get(completion_name))
        if completion_name
        else None
    )
    completion_path = None
    new_completion_path = None
    if completion_name:
        if not isinstance(completion_entry, dict):
            raise ValueError(
                f"Binary '{name}' references missing completion '{completion_name}'"
            )
        owner = str(completion_entry.get("binary", "") or "")
        if owner not in {"", name}:
            raise ValueError(
                f"Completion '{completion_name}' belongs to binary '{owner}'"
            )
        completion_path = completions._resolve_entry_path(completion_entry)
        new_completion_path = completions._completion_root(
            str(completion_entry.get("scope", "common")),
            str(completion_entry.get("host", "") or "") or None,
        ) / completions._completion_file_name(
            new_name, str(completion_entry.get("kind", "zsh") or "zsh")
        )
        if completion_path != new_completion_path and completions._lexists(
            new_completion_path
        ):
            raise ValueError(
                f"Completion destination already exists: {new_completion_path}"
            )

    backup = backup_binary(name, include_git_safety=True)
    data = load_binaries_manifest()
    binaries = data.setdefault("binaries", {})
    entry = deepcopy(binaries.get(name))
    completions_data = completions.load_completions_manifest()
    if not isinstance(entry, dict):
        raise ManifestValueError(f"Binary '{name}' disappeared after backup")
    transaction_paths = [
        binary_path,
        new_binary_path,
        _default_binaries_manifest_path(),
        Path(completions.completions_file()),
    ]
    if completion_path is not None:
        transaction_paths.append(completion_path)
    if new_completion_path is not None:
        transaction_paths.append(new_completion_path)
    try:
        with FilesystemTransaction(transaction_paths) as transaction:
            if _lexists(binary_path) and binary_path != new_binary_path:
                transaction_move(binary_path, new_binary_path)
            source_rel = Path(str(entry.get("source_path", "")))
            entry["source_path"] = str(source_rel.with_name(new_name))
            entry["target_name"] = new_name
            binaries.pop(name, None)
            binaries[new_name] = entry
            if completion_name and isinstance(completion_entry, dict):
                live_completion = completions_data["completions"].get(completion_name)
                if not isinstance(live_completion, dict):
                    raise ValueError(
                        f"Completion '{completion_name}' disappeared after backup"
                    )
                if (
                    completion_path is not None
                    and new_completion_path is not None
                    and completions._lexists(completion_path)
                    and completion_path != new_completion_path
                ):
                    completions._ensure_parent(new_completion_path)
                    transaction_move(completion_path, new_completion_path)
                live_completion["binary"] = new_name
                live_completion["target_name"] = new_name
                if new_completion_path is not None:
                    live_completion["source_path"] = str(
                        new_completion_path.relative_to(
                            runtime_path("dotfiles", DOTFILES_DIR)
                        )
                    )
                completions_data["completions"][completion_name] = live_completion
            completions.save_completions_manifest(completions_data)
            save_binaries_manifest(data)
            transaction.commit()
    except Exception:
        completions._invalidate_completion_caches()
        raise
    return {"name": name, "new_name": new_name, **backup}


def move_binary(name: str, *, scope: str, host: str | None = None) -> dict[str, Any]:
    data = load_binaries_manifest()
    binaries = data.setdefault("binaries", {})
    entry = deepcopy(binaries.get(name))
    if not isinstance(entry, dict):
        raise ManifestValueError(f"Binary '{name}' not found")
    if scope == "host" and not host:
        raise ValueError("moving to host scope requires --for-host")
    _assert_exclusive_binary_source(data, name, entry, "move")
    current_binary_path = _resolve_entry_path(entry)
    target_binary_path = (
        _binary_root(scope, host) / Path(str(entry.get("target_name", name))).name
    )
    if current_binary_path != target_binary_path and _lexists(target_binary_path):
        raise ValueError(f"Binary destination already exists: {target_binary_path}")

    completions_data = completions.load_completions_manifest()
    completion_name = str(entry.get("completion_name", "") or "")
    completion_entry = (
        deepcopy(completions_data.setdefault("completions", {}).get(completion_name))
        if completion_name
        else None
    )
    completion_path = None
    target_completion_path = None
    if completion_name:
        if not isinstance(completion_entry, dict):
            raise ValueError(
                f"Binary '{name}' references missing completion '{completion_name}'"
            )
        completion_path = completions._resolve_entry_path(completion_entry)
        target_completion_path = completions._completion_root(scope, host) / (
            completions._completion_file_name(
                str(completion_entry.get("target_name", name)),
                str(completion_entry.get("kind", "zsh") or "zsh"),
            )
        )
        if completion_path != target_completion_path and completions._lexists(
            target_completion_path
        ):
            raise ValueError(
                f"Completion destination already exists: {target_completion_path}"
            )

    backup = backup_binary(name, include_git_safety=True)
    data = load_binaries_manifest()
    binaries = data.setdefault("binaries", {})
    entry = deepcopy(binaries.get(name))
    completions_data = completions.load_completions_manifest()
    if not isinstance(entry, dict):
        raise ManifestValueError(f"Binary '{name}' disappeared after backup")
    transaction_paths = [
        current_binary_path,
        target_binary_path,
        _default_binaries_manifest_path(),
        Path(completions.completions_file()),
    ]
    if completion_path is not None:
        transaction_paths.append(completion_path)
    if target_completion_path is not None:
        transaction_paths.append(target_completion_path)
    try:
        with FilesystemTransaction(transaction_paths) as transaction:
            _ensure_target_parent(target_binary_path)
            if (
                _lexists(current_binary_path)
                and current_binary_path != target_binary_path
            ):
                transaction_move(current_binary_path, target_binary_path)
            entry["scope"] = scope
            if scope == "host":
                entry["host"] = host
            else:
                entry.pop("host", None)
            entry["source_path"] = str(
                target_binary_path.relative_to(runtime_path("dotfiles", DOTFILES_DIR))
            )
            binaries[name] = entry
            if completion_name:
                live_completion = completions_data["completions"].get(completion_name)
                if not isinstance(live_completion, dict):
                    raise ValueError(
                        f"Completion '{completion_name}' disappeared after backup"
                    )
                if (
                    completion_path is not None
                    and target_completion_path is not None
                    and completions._lexists(completion_path)
                    and completion_path != target_completion_path
                ):
                    completions._ensure_parent(target_completion_path)
                    transaction_move(completion_path, target_completion_path)
                live_completion["scope"] = scope
                if scope == "host":
                    live_completion["host"] = host
                else:
                    live_completion.pop("host", None)
                if target_completion_path is not None:
                    live_completion["source_path"] = str(
                        target_completion_path.relative_to(
                            runtime_path("dotfiles", DOTFILES_DIR)
                        )
                    )
                live_completion["binary"] = name
                completions_data["completions"][completion_name] = live_completion
            completions.save_completions_manifest(completions_data)
            save_binaries_manifest(data)
            transaction.commit()
    except Exception:
        completions._invalidate_completion_caches()
        raise
    return {"name": name, "scope": scope, "host": host or "", **backup}


def set_binary_enabled(
    name: str, enabled: bool | None = None, toggle: bool = False
) -> dict[str, Any]:
    updated = set_binaries_enabled([name], enabled=enabled, toggle=toggle)
    return updated[0]


def set_binaries_enabled(
    names: list[str], enabled: bool | None = None, toggle: bool = False
) -> list[dict[str, Any]]:
    data = load_binaries_manifest()
    binaries = data.setdefault("binaries", {})
    normalized = [validate_name_component(name, "binary name") for name in names]
    missing = [name for name in normalized if not isinstance(binaries.get(name), dict)]
    if missing:
        raise ValueError(f"Binary not found: {', '.join(missing)}")
    results: list[dict[str, Any]] = []
    for name in normalized:
        entry = binaries[name]
        current = bool(entry.get("enabled", True))
        entry["enabled"] = (not current) if toggle else bool(enabled)
        results.append({"name": name, "enabled": bool(entry["enabled"])})
    _save_binaries_manifest_transactional(data)
    return results


def sync_completion(name: str, *, write_stub: bool = False) -> dict[str, Any]:
    raise ValueError(
        "bin sync-completion was replaced by `dotcli completion add|edit|move`"
    )


def generate_completion(name: str) -> dict[str, Any]:
    info = show_binary(name)
    entry = info["entry"]
    completion_name = str(entry.get("completion_name", "") or name)
    return generate_managed_completion(completion_name)


def _has_shebang(path: Path) -> bool:
    try:
        first_line = path.open("r", encoding="utf-8", errors="ignore").readline()
    except OSError:
        return False
    return first_line.startswith("#!")


def binary_doctor(name: str | None = None) -> list[dict[str, Any]]:
    # Doctor should validate manifest/runtime viability without invoking git once
    # per row. Git status is a presentation concern and made `/binaries` hang on
    # slow Termux worktrees.
    rows = binary_rows(include_git_status=False)
    if name:
        rows = [row for row in rows if row["name"] == name]
        if not rows:
            raise ValueError(f"Binary '{name}' not found")
    issues: list[dict[str, Any]] = []
    duplicates = {row["name"] for row in inventory_rows(kind="shadow-map")}
    for row in rows:
        problems: list[str] = []
        path = row.get("path")
        if row["asset_kind"] == "binary" and not row["exists"]:
            problems.append("missing binary file")
        if (row["kind"] in {"script", "wrapper"} and not row["executable"]) and (
            row["asset_kind"] == "binary"
        ):
            problems.append("binary is not executable")
        if (
            row["asset_kind"] == "binary"
            and row["kind"] in {"script", "wrapper"}
            and row["exists"]
            and isinstance(path, Path)
            and not _has_shebang(path)
        ):
            problems.append("script entry is missing first-line shebang")
        if row["completion_enabled"] and row["completion_status"] == "missing":
            problems.append("completion metadata exists but file is missing")
        if row["completion_name"] and not row["completion_enabled"]:
            problems.append("binary references a disabled completion")
        if row["asset_kind"] == "binary" and row.get("enabled", True):
            entry = (
                row.get("entry", {}) if isinstance(row.get("entry", {}), dict) else {}
            )
            problems.extend(missing_capabilities(row["name"], entry))
            problems.extend(manifest_capability_drift(row["name"], entry))
        if row["name"] in duplicates:
            problems.append("command shadows or is shadowed by another managed entry")
        issues.append(
            {
                "name": row["name"],
                "asset_kind": row["asset_kind"],
                "scope": row["scope"],
                "host": row["host"],
                "exists": row["exists"],
                "completion_status": row["completion_status"],
                "git_status": row.get("git_status", ""),
                "problems": problems,
            }
        )
    return issues


def edit_binary_targets(name: str, *, completion: bool = False) -> list[Path]:
    entry = dict(load_binaries_manifest().setdefault("binaries", {}).get(name) or {})
    if not entry:
        raise ValueError(f"Binary '{name}' not found")
    paths: list[Path] = []
    if _asset_kind(entry) == "binary":
        paths.append(_resolve_entry_path(entry))
    if completion:
        completion_name = str(entry.get("completion_name", "") or "")
        if completion_name:
            paths.extend(edit_completion_targets(completion_name))
    return paths


def binary_names(*, include_completion_assets: bool = False) -> list[str]:
    data = load_binaries_manifest()
    binaries = data.get("binaries", {}) or {}
    return [
        name
        for name, entry in sorted(binaries.items(), key=_entry_name_sort_key)
        if isinstance(entry, dict)
        and (include_completion_assets or _asset_kind(entry) == "binary")
    ]


def binary_tags(*, include_completion_assets: bool = False) -> list[str]:
    tags: set[str] = set()
    for row in binary_rows(include_completion_assets=include_completion_assets):
        tags.update(str(tag) for tag in row.get("tags", []))
    return sorted(tags)
