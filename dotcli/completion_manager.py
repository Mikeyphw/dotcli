from __future__ import annotations

import os as _os
import re
from copy import deepcopy
from pathlib import Path
from typing import Any

from dotcli.completion_kinds import COMPLETION_KINDS
from dotcli.runtime_context import runtime_path

from .asset_transactions import (
    FilesystemTransaction,
    ensure_transaction_directory,
    transaction_move,
    transaction_roots,
    transaction_unlink,
)
from .cancellation import run_cancellable
from .completion_renderers import (
    LEGACY_GENERIC_RENDERER_IDS,
    registered_renderer_ids,
    render_completion,
    renderer_id_for_entry,
)
from .config_io import atomic_write_text, dump_yaml, load_yaml
from .config_revisions import (
    ConfigurationConflict,
    configuration_exists,
    revision_scope_active,
)
from .config_validation import (
    format_config_error,
    validate_binaries_config,
    validate_completions_config,
)
from .errors import ManifestValueError
from .host_resolution import get_host
from .invariants import confined_path, validate_host_id, validate_name_component
from .paths import DOTCLI_DIR as _DOTCLI_DIR
from .paths import DOTFILES_DIR, binaries_file, completions_file

# Preserve established module-level imports for existing callers.
DOTCLI_DIR = _DOTCLI_DIR
os = _os


DEFAULT_COMPLETION_KINDS = list(COMPLETION_KINDS)
COMPDEF_RE = re.compile(r"^\s*#compdef\s+(.+?)\s*$")
_LEGACY_MIGRATION_CACHE_KEY: (
    tuple[tuple[str, int, int, int, int, int], tuple[str, int, int, int, int, int]]
    | None
) = None
_COMPLETIONS_MANIFEST_CACHE: dict[
    tuple[str, int, int, int, int, int], dict[str, Any]
] = {}
_COMPLETION_ROWS_CACHE: dict[
    tuple[tuple[str, int, int, int, int, int], str | None, str | None, str | None],
    list[dict[str, Any]],
] = {}


def _empty_manifest() -> dict[str, Any]:
    return {"completions": {}}


def _path_state(path: Path) -> tuple[str, int, int, int, int, int]:
    try:
        stat_result = path.stat()
    except OSError:
        return (str(path), -1, -1, -1, -1, -1)
    return (
        str(path),
        stat_result.st_mtime_ns,
        stat_result.st_size,
        stat_result.st_dev,
        stat_result.st_ino,
        stat_result.st_ctime_ns,
    )


def _invalidate_completion_caches() -> None:
    global _LEGACY_MIGRATION_CACHE_KEY
    _LEGACY_MIGRATION_CACHE_KEY = None
    _COMPLETIONS_MANIFEST_CACHE.clear()
    _COMPLETION_ROWS_CACHE.clear()


def load_completions_manifest(path: Path | None = None) -> dict[str, Any]:
    migrate_legacy_completion_assets()
    manifest_path = path or Path(completions_file())
    if not configuration_exists(manifest_path):
        return _empty_manifest()
    cache_key = _path_state(manifest_path)
    cached = _COMPLETIONS_MANIFEST_CACHE.get(cache_key)
    if cached is not None and not revision_scope_active():
        return deepcopy(cached)
    try:
        data = load_yaml(manifest_path)
        validate_completions_config(data, manifest_path)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        raise ValueError(format_config_error(exc, manifest_path)) from exc
    manifest = dict(data) if isinstance(data, dict) else _empty_manifest()
    _COMPLETIONS_MANIFEST_CACHE[cache_key] = deepcopy(manifest)
    return manifest


def save_completions_manifest(data: dict[str, Any], path: Path | None = None) -> None:
    manifest_path = path or Path(completions_file())
    validate_completions_config(data, manifest_path)
    dump_yaml(manifest_path, data)
    _invalidate_completion_caches()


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


def _ensure_parent(path: Path) -> None:
    ensure_transaction_directory(path.parent)


def _lexists(path: Path) -> bool:
    return path.is_symlink() or path.exists()


def _binaries_manifest_path() -> Path:
    return Path(binaries_file())


def _completions_manifest_path() -> Path:
    return Path(completions_file())


def _load_binaries_for_relationships() -> dict[str, Any]:
    path = _binaries_manifest_path()
    if not configuration_exists(path):
        return {"binaries": {}}
    data = load_yaml(path)
    validate_binaries_config(data, path)
    return dict(data) if isinstance(data, dict) else {"binaries": {}}


def _save_binaries_for_relationships(data: dict[str, Any]) -> None:
    path = _binaries_manifest_path()
    validate_binaries_config(data, path)
    dump_yaml(path, data)


def _completion_semantics(entry: dict[str, Any]) -> tuple[Any, ...]:
    return (
        str(entry.get("scope", "common")),
        str(entry.get("host", "") or ""),
        str(entry.get("target_name", "")),
        str(entry.get("source_path", "")),
        str(entry.get("kind", "zsh") or "zsh"),
        str(entry.get("generated_by", "") or ""),
    )


def _validate_binary_link(
    binaries_data: dict[str, Any],
    completions_data: dict[str, Any],
    *,
    binary: str,
    completion_name: str,
) -> None:
    binaries = binaries_data.setdefault("binaries", {})
    completions = completions_data.setdefault("completions", {})
    binary_entry = binaries.get(binary)
    completion_entry = completions.get(completion_name)
    if not isinstance(binary_entry, dict):
        raise ManifestValueError(f"Binary '{binary}' not found")
    if not isinstance(completion_entry, dict):
        raise ManifestValueError(f"Completion '{completion_name}' not found")
    existing_completion = str(binary_entry.get("completion_name", "") or "")
    if existing_completion and existing_completion != completion_name:
        raise ValueError(
            f"Binary '{binary}' is already linked to completion "
            f"'{existing_completion}'"
        )
    existing_binary = str(completion_entry.get("binary", "") or "")
    if existing_binary and existing_binary != binary:
        raise ValueError(
            f"Completion '{completion_name}' is already linked to binary "
            f"'{existing_binary}'"
        )


def _attach_binary_link(
    binaries_data: dict[str, Any],
    completions_data: dict[str, Any],
    *,
    binary: str,
    completion_name: str,
) -> None:
    _validate_binary_link(
        binaries_data,
        completions_data,
        binary=binary,
        completion_name=completion_name,
    )
    binary_entry = binaries_data["binaries"][binary]
    completion_entry = completions_data["completions"][completion_name]
    binary_entry["completion_name"] = completion_name
    completion_entry["binary"] = binary


def _detach_binary_link(
    binaries_data: dict[str, Any],
    completions_data: dict[str, Any],
    *,
    completion_name: str,
) -> None:
    completion_entry = completions_data.setdefault("completions", {}).get(
        completion_name
    )
    if not isinstance(completion_entry, dict):
        return
    binary = str(completion_entry.get("binary", "") or "")
    if binary:
        binary_entry = binaries_data.setdefault("binaries", {}).get(binary)
        if (
            isinstance(binary_entry, dict)
            and str(binary_entry.get("completion_name", "") or "") == completion_name
        ):
            binary_entry.pop("completion_name", None)
    completion_entry.pop("binary", None)


def _write_completion_stub(
    path: Path, command_name: str, aliases: list[str] | None = None
) -> None:
    if path.exists():
        return
    _ensure_parent(path)
    compdef_names = [command_name, *(aliases or [])]
    atomic_write_text(
        path,
        "\n".join(
            [
                f"#compdef {' '.join(compdef_names)}",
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


def _entry_sort_key(item: tuple[str, dict[str, Any]]) -> tuple[str, str, str]:
    name, entry = item
    return (str(entry.get("scope", "common")), str(entry.get("host", "") or ""), name)


def _resolve_entry_path(entry: dict[str, Any]) -> Path:
    source_path = str(entry.get("source_path", "")).strip()
    if not source_path:
        raise ValueError("completion entry is missing source_path")
    return confined_path(
        runtime_path("dotfiles", DOTFILES_DIR), source_path, "completion source_path"
    )


def _contexts_match(entry: dict[str, Any], context: str | None = None) -> bool:
    if not context:
        return True
    only_contexts = set(entry.get("contexts", []) or [])
    excluded = set(entry.get("exclude_contexts", []) or [])
    if only_contexts and context not in only_contexts:
        return False
    return context not in excluded


def _compdef_targets(path: Path) -> list[str]:
    if not path.exists():
        return []
    try:
        first = path.read_text(encoding="utf-8", errors="ignore").splitlines()[0]
    except (OSError, IndexError):
        return []
    match = COMPDEF_RE.match(first)
    if not match:
        return []
    return [item for item in match.group(1).split() if item.strip()]


def project_legacy_completion_assets(
    binaries_data: dict,
    completions_data: dict,
    binaries_path: Path,
    completions_path: Path,
) -> tuple[dict, dict, bool]:
    """Project the native legacy migration without mutating input or disk."""
    binaries_data = deepcopy(binaries_data)
    completions_data = deepcopy(completions_data)
    binaries = dict(binaries_data.get("binaries", {}) or {})
    completions = dict(completions_data.get("completions", {}) or {})
    changed = False

    def merge_candidate(completion_name: str, candidate: dict[str, Any]) -> None:
        nonlocal changed
        existing = completions.get(completion_name)
        if existing is None:
            completions[completion_name] = candidate
            changed = True
            return
        if not isinstance(existing, dict):
            raise ManifestValueError(
                f"Legacy completion migration collision for '{completion_name}'"
            )
        if _completion_semantics(existing) != _completion_semantics(candidate):
            raise ValueError(
                f"Legacy completion migration collision for '{completion_name}': "
                "existing completion has different ownership or payload"
            )
        candidate_binary = str(candidate.get("binary", "") or "")
        existing_binary = str(existing.get("binary", "") or "")
        if candidate_binary and existing_binary not in {"", candidate_binary}:
            raise ValueError(
                f"Legacy completion migration collision for '{completion_name}': "
                f"already linked to binary '{existing_binary}'"
            )
        if candidate_binary and not existing_binary:
            existing["binary"] = candidate_binary
            completions[completion_name] = existing
            changed = True

    for name, entry in list(binaries.items()):
        if not isinstance(entry, dict):
            continue
        completion = dict(entry.get("completion", {}) or {})
        asset_kind = str(entry.get("asset_kind", "binary") or "binary")
        if asset_kind == "completion_only":
            completion_name = name
            candidate = {
                "enabled": bool(entry.get("enabled", True)),
                "scope": str(entry.get("scope", "common")),
                "host": str(entry.get("host", "") or ""),
                "target_name": str(entry.get("target_name", name)),
                "source_path": str(completion.get("path", "")),
                "kind": str(completion.get("kind", "zsh") or "zsh"),
                "description": str(entry.get("description", "") or ""),
                "tags": list(entry.get("tags", []) or []),
                "aliases": list(entry.get("aliases", []) or []),
                "generated_by": str(completion.get("generated_by", "") or ""),
            }
            if not candidate["host"]:
                candidate.pop("host", None)
            merge_candidate(completion_name, candidate)
            binaries.pop(name, None)
            changed = True
            continue
        if not completion:
            continue
        completion_name = str(entry.get("completion_name", "") or name)
        candidate = {
            "enabled": bool(completion.get("enabled", True)),
            "scope": str(entry.get("scope", "common")),
            "host": str(entry.get("host", "") or ""),
            "target_name": str(entry.get("target_name", name)),
            "source_path": str(completion.get("path", "")),
            "kind": str(completion.get("kind", "zsh") or "zsh"),
            "description": str(entry.get("description", "") or ""),
            "tags": list(entry.get("tags", []) or []),
            "aliases": list(entry.get("aliases", []) or []),
            "generated_by": str(completion.get("generated_by", "") or ""),
            "binary": name,
        }
        if not candidate["host"]:
            candidate.pop("host", None)
        merge_candidate(completion_name, candidate)
        entry["completion_name"] = completion_name
        entry.pop("completion", None)
        binaries[name] = entry
        changed = True
    if changed:
        binaries_data["binaries"] = binaries
        completions_data["completions"] = completions
        validate_binaries_config(binaries_data, binaries_path)
        validate_completions_config(completions_data, completions_path)
    return binaries_data, completions_data, changed


def migrate_legacy_completion_assets() -> None:
    global _LEGACY_MIGRATION_CACHE_KEY
    binaries_path = _binaries_manifest_path()
    completions_path = _completions_manifest_path()
    cache_key = (_path_state(binaries_path), _path_state(completions_path))
    if _LEGACY_MIGRATION_CACHE_KEY == cache_key and not revision_scope_active():
        return
    if not configuration_exists(binaries_path):
        _LEGACY_MIGRATION_CACHE_KEY = cache_key
        return
    try:
        binaries_data = load_yaml(binaries_path)
        validate_binaries_config(binaries_data, binaries_path)
    except ConfigurationConflict:
        raise
    except (OSError, RuntimeError, TypeError, ValueError):
        _LEGACY_MIGRATION_CACHE_KEY = cache_key
        return
    completions_data = _empty_manifest()
    if configuration_exists(completions_path):
        try:
            completions_data = load_yaml(completions_path)
            validate_completions_config(completions_data, completions_path)
        except ConfigurationConflict:
            raise
        except (OSError, RuntimeError, TypeError, ValueError):
            completions_data = _empty_manifest()
    binaries_data, completions_data, changed = project_legacy_completion_assets(
        binaries_data, completions_data, binaries_path, completions_path
    )
    if changed:
        with FilesystemTransaction([binaries_path, completions_path]) as transaction:
            dump_yaml(completions_path, completions_data)
            dump_yaml(binaries_path, binaries_data)
            transaction.commit()
        _invalidate_completion_caches()
        _LEGACY_MIGRATION_CACHE_KEY = (
            _path_state(binaries_path),
            _path_state(completions_path),
        )
        return
    _LEGACY_MIGRATION_CACHE_KEY = cache_key


def _default_entry(
    name: str,
    *,
    target_name: str,
    scope: str,
    host: str | None = None,
    kind: str = "zsh",
    description: str = "",
    tags: list[str] | None = None,
    generated_by: str = "",
    binary: str | None = None,
    aliases: list[str] | None = None,
    contexts: list[str] | None = None,
    source_path: str | None = None,
) -> dict[str, Any]:
    host_value = host if scope == "host" else None
    source_rel = (
        Path(source_path)
        if source_path
        else Path("common" if scope == "common" else host_value or "")
        / "completions"
        / _completion_file_name(target_name, kind)
    )
    entry: dict[str, Any] = {
        "enabled": True,
        "scope": scope,
        "target_name": target_name,
        "source_path": source_rel.as_posix(),
        "kind": kind,
        "description": description,
        "tags": list(tags or []),
        "aliases": list(aliases or []),
    }
    if host_value:
        entry["host"] = host_value
    if generated_by:
        entry["generated_by"] = generated_by
    if binary:
        entry["binary"] = binary
    if contexts:
        entry["contexts"] = list(contexts)
    return entry


def _entry_row(name: str, entry: dict[str, Any]) -> dict[str, Any]:
    path = _resolve_entry_path(entry)
    compdef_targets = _compdef_targets(path)
    return {
        "name": name,
        "enabled": bool(entry.get("enabled", True)),
        "scope": str(entry.get("scope", "common")),
        "host": str(entry.get("host", "") or ""),
        "target_name": str(entry.get("target_name", name)),
        "path": path,
        "source_path": str(entry.get("source_path", "")),
        "kind": str(entry.get("kind", "zsh") or "zsh"),
        "description": str(entry.get("description", "") or ""),
        "tags": list(entry.get("tags", []) or []),
        "aliases": list(entry.get("aliases", []) or []),
        "generated_by": str(entry.get("generated_by", "") or ""),
        "binary": str(entry.get("binary", "") or ""),
        "exists": path.exists(),
        "compdef_targets": compdef_targets,
        "entry": deepcopy(entry),
    }


def completion_rows(
    *, scope: str | None = None, host: str | None = None, context: str | None = None
) -> list[dict[str, Any]]:
    manifest_path = Path(completions_file())
    cache_key = (_path_state(manifest_path), scope, host, context)
    cached = _COMPLETION_ROWS_CACHE.get(cache_key)
    if cached is not None:
        return deepcopy(cached)
    data = load_completions_manifest(manifest_path)
    rows = [
        _entry_row(name, entry)
        for name, entry in sorted(
            (data.get("completions", {}) or {}).items(), key=_entry_sort_key
        )
        if isinstance(entry, dict)
    ]
    if scope:
        rows = [row for row in rows if row["scope"] == scope]
    if host:
        rows = [row for row in rows if row["scope"] != "host" or row["host"] == host]
    if context:
        rows = [row for row in rows if _contexts_match(row["entry"], context)]
    _COMPLETION_ROWS_CACHE[cache_key] = deepcopy(rows)
    return rows


def completion_names() -> list[str]:
    return [row["name"] for row in completion_rows()]


def show_completion(name: str) -> dict[str, Any]:
    data = load_completions_manifest()
    entry = dict((data.get("completions", {}) or {}).get(name) or {})
    if not entry:
        raise ValueError(f"Completion '{name}' not found")
    return {"name": name, "entry": entry, "row": _entry_row(name, entry)}


def find_completion_for_binary(
    binary_name: str,
    *,
    target_name: str,
    scope: str,
    host: str | None = None,
    context: str | None = None,
) -> dict[str, Any] | None:
    rows = completion_rows(scope=scope, host=host, context=context)
    for row in rows:
        if row["binary"] == binary_name:
            return row
    for row in rows:
        if (
            row["target_name"] == target_name
            and row["scope"] == scope
            and (scope != "host" or row["host"] == (host or ""))
        ):
            return row
    return None


def add_completion(
    name: str,
    *,
    target_name: str,
    scope: str = "common",
    host: str | None = None,
    kind: str = "zsh",
    description: str = "",
    tags: list[str] | None = None,
    generated_by: str = "",
    binary: str | None = None,
    aliases: list[str] | None = None,
    contexts: list[str] | None = None,
    source_path: str | None = None,
) -> dict[str, Any]:
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Completion name is required unless --interactive is used")
    name = validate_name_component(name, "completion name")
    target_name = validate_name_component(target_name, "completion target_name")
    if scope == "host" and not host:
        host = get_host()
    data = load_completions_manifest()
    completions = data.setdefault("completions", {})
    if name in completions:
        raise ValueError(f"Completion '{name}' already exists")
    entry = _default_entry(
        name,
        target_name=target_name,
        scope=scope,
        host=host,
        kind=kind,
        description=description,
        tags=tags,
        generated_by=generated_by,
        binary=binary,
        aliases=aliases,
        contexts=contexts,
        source_path=source_path,
    )
    completion_path = _resolve_entry_path(entry)
    if source_path is None and not generated_by and _lexists(completion_path):
        raise ValueError(
            f"Completion destination already exists and is unmanaged: {completion_path}"
        )
    binaries_data = _load_binaries_for_relationships()
    completions[name] = entry
    if binary:
        _attach_binary_link(binaries_data, data, binary=binary, completion_name=name)
    transaction_paths = [
        _completions_manifest_path(),
        _binaries_manifest_path(),
        completion_path,
    ]
    try:
        with FilesystemTransaction(transaction_paths) as transaction:
            if not generated_by and source_path is None:
                _write_completion_stub(completion_path, target_name, aliases=aliases)
            save_completions_manifest(data)
            if binary:
                _save_binaries_for_relationships(binaries_data)
            transaction.commit()
    except Exception:
        _invalidate_completion_caches()
        raise
    return {"name": name, "path": completion_path}


def remove_completion(name: str) -> dict[str, Any]:
    data = load_completions_manifest()
    completions = data.setdefault("completions", {})
    entry = dict(completions.get(name) or {})
    if not entry:
        raise ValueError(f"Completion '{name}' not found")
    path = _resolve_entry_path(entry)
    binaries_data = _load_binaries_for_relationships()
    _detach_binary_link(binaries_data, data, completion_name=name)
    try:
        with FilesystemTransaction(
            [path, _completions_manifest_path(), _binaries_manifest_path()]
        ) as transaction:
            if _lexists(path):
                transaction_unlink(path)
            completions.pop(name, None)
            save_completions_manifest(data)
            _save_binaries_for_relationships(binaries_data)
            transaction.commit()
    except Exception:
        _invalidate_completion_caches()
        raise
    return {"name": name, "path": path}


def rename_completion(name: str, new_name: str) -> dict[str, Any]:
    name = validate_name_component(name, "completion name")
    new_name = validate_name_component(new_name, "new completion name")
    data = load_completions_manifest()
    completions = data.setdefault("completions", {})
    entry = dict(completions.get(name) or {})
    if not entry:
        raise ValueError(f"Completion '{name}' not found")
    if new_name in completions:
        raise ValueError(f"Completion '{new_name}' already exists")
    path = _resolve_entry_path(entry)
    binaries_data = _load_binaries_for_relationships()
    binary = str(entry.get("binary", "") or "")
    if binary:
        binary_entry = binaries_data.setdefault("binaries", {}).get(binary)
        if (
            isinstance(binary_entry, dict)
            and str(binary_entry.get("completion_name", "") or "") == name
        ):
            binary_entry["completion_name"] = new_name
    try:
        with FilesystemTransaction(
            [path, _completions_manifest_path(), _binaries_manifest_path()]
        ) as transaction:
            completions.pop(name, None)
            completions[new_name] = entry
            save_completions_manifest(data)
            if binary:
                _save_binaries_for_relationships(binaries_data)
            transaction.commit()
    except Exception:
        _invalidate_completion_caches()
        raise
    return {"name": name, "new_name": new_name, "path": path}


def move_completion(
    name: str, *, scope: str, host: str | None = None
) -> dict[str, Any]:
    data = load_completions_manifest()
    completions = data.setdefault("completions", {})
    entry = dict(completions.get(name) or {})
    if not entry:
        raise ValueError(f"Completion '{name}' not found")
    if scope == "host" and not host:
        host = get_host()
    path = _resolve_entry_path(entry)
    target = _completion_root(scope, host) / _completion_file_name(
        str(entry.get("target_name", name)), str(entry.get("kind", "zsh") or "zsh")
    )
    if path != target and _lexists(target):
        raise ValueError(f"Completion destination already exists: {target}")
    try:
        with FilesystemTransaction(
            [path, target, _completions_manifest_path()]
        ) as transaction:
            _ensure_parent(target)
            if _lexists(path) and path != target:
                transaction_move(path, target)
            entry["scope"] = scope
            entry["source_path"] = str(
                target.relative_to(runtime_path("dotfiles", DOTFILES_DIR))
            )
            if scope == "host":
                entry["host"] = host
            else:
                entry.pop("host", None)
            completions[name] = entry
            save_completions_manifest(data)
            transaction.commit()
    except Exception:
        _invalidate_completion_caches()
        raise
    return {"name": name, "path": target, "scope": scope, "host": host or ""}


def set_completion_enabled(
    name: str, *, enabled: bool | None = None, toggle: bool = False
) -> dict[str, Any]:
    updated = set_completions_enabled([name], enabled=enabled, toggle=toggle)
    return updated[0]


def set_completions_enabled(
    names: list[str], *, enabled: bool | None = None, toggle: bool = False
) -> list[dict[str, Any]]:
    data = load_completions_manifest()
    completions = data.setdefault("completions", {})
    normalized = [validate_name_component(name, "completion name") for name in names]
    missing = [
        name for name in normalized if not isinstance(completions.get(name), dict)
    ]
    if missing:
        raise ValueError(f"Completion not found: {', '.join(missing)}")
    results: list[dict[str, Any]] = []
    with FilesystemTransaction(
        transaction_roots([_completions_manifest_path()])
    ) as transaction:
        for name in normalized:
            entry = completions[name]
            current = bool(entry.get("enabled", True))
            entry["enabled"] = (not current) if toggle else bool(enabled)
            results.append({"name": name, "enabled": bool(entry["enabled"])})
        save_completions_manifest(data)
        transaction.commit()
    return results


def relink_completion(
    name: str,
    *,
    target_name: str | None = None,
    binary: str | None = None,
    scope: str | None = None,
    host: str | None = None,
) -> dict[str, Any]:
    data = load_completions_manifest()
    entry = (data.setdefault("completions", {})).get(name)
    if not isinstance(entry, dict):
        raise ManifestValueError(f"Completion '{name}' not found")
    old_path = _resolve_entry_path(entry)
    next_scope = scope or str(entry.get("scope", "common"))
    next_host = host if next_scope == "host" else None
    if next_scope == "host" and not next_host:
        next_host = get_host()
    next_target = target_name or str(entry.get("target_name", name))
    next_target = validate_name_component(next_target, "completion target_name")
    next_kind = str(entry.get("kind", "zsh") or "zsh")
    new_path = _completion_root(next_scope, next_host) / _completion_file_name(
        next_target, next_kind
    )
    if old_path != new_path and _lexists(new_path):
        raise ValueError(f"Completion destination already exists: {new_path}")
    binaries_data = _load_binaries_for_relationships()
    old_binary = str(entry.get("binary", "") or "")
    if binary is not None:
        _detach_binary_link(binaries_data, data, completion_name=name)
        if binary:
            entry["binary"] = binary
            _attach_binary_link(
                binaries_data, data, binary=binary, completion_name=name
            )
        else:
            entry.pop("binary", None)
    transaction_paths = [
        old_path,
        new_path,
        _completions_manifest_path(),
        _binaries_manifest_path(),
    ]
    try:
        with FilesystemTransaction(transaction_paths) as transaction:
            if _lexists(old_path) and old_path != new_path:
                _ensure_parent(new_path)
                transaction_move(old_path, new_path)
            entry["scope"] = next_scope
            entry["target_name"] = next_target
            entry["source_path"] = str(
                new_path.relative_to(runtime_path("dotfiles", DOTFILES_DIR))
            )
            if next_scope == "host" and next_host:
                entry["host"] = next_host
            else:
                entry.pop("host", None)
            data["completions"][name] = entry
            save_completions_manifest(data)
            if binary is not None or old_binary:
                _save_binaries_for_relationships(binaries_data)
            transaction.commit()
    except Exception:
        _invalidate_completion_caches()
        raise
    return {
        "name": name,
        "path": new_path,
        "target_name": next_target,
        "scope": next_scope,
        "host": next_host or "",
    }


def generate_completion(name: str) -> dict[str, Any]:
    info = show_completion(name)
    entry = dict(info["entry"])
    generated_by = str(entry.get("generated_by", "")).strip()
    if not generated_by:
        raise ValueError(f"Completion '{name}' does not define generated_by")
    path = _resolve_entry_path(entry)
    _ensure_parent(path)
    renderer_ids = registered_renderer_ids()
    if (
        generated_by in renderer_ids
        or generated_by in LEGACY_GENERIC_RENDERER_IDS
        or renderer_id_for_entry(entry, name) in renderer_ids
    ):
        rendered = render_completion(name, entry)
    else:
        result = run_cancellable(
            generated_by, shell=True, text=True, capture_output=True, check=True
        )
        rendered = result.stdout
    atomic_write_text(path, rendered, new_mode=0o666)
    _invalidate_completion_caches()
    return {"name": name, "path": path, "renderer": renderer_id_for_entry(entry, name)}


def edit_completion_targets(name: str) -> list[Path]:
    return [_resolve_entry_path(show_completion(name)["entry"])]


def completion_inventory(
    *, scope: str | None = None, host: str | None = None
) -> list[dict[str, Any]]:
    managed = {_resolve_entry_path(row["entry"]) for row in completion_rows()}
    rows: list[dict[str, Any]] = []
    roots: list[tuple[str, str | None, Path]] = []
    if scope in {None, "common"}:
        roots.append(("common", None, _completion_root("common")))
    if scope in {None, "host"}:
        hosts = (
            [host]
            if host
            else [
                path.name
                for path in runtime_path("dotfiles", DOTFILES_DIR).iterdir()
                if path.is_dir() and (path / "completions").exists()
            ]
        )
        for host_name in sorted(set(hosts)):
            if host_name in {"common", "bin"}:
                continue
            roots.append(("host", host_name, _completion_root("host", host_name)))
    for current_scope, current_host, root in roots:
        if not root.exists():
            continue
        for path in sorted(
            candidate for candidate in root.iterdir() if candidate.is_file()
        ):
            if path in managed:
                continue
            rows.append(
                {
                    "kind": "orphaned-completion",
                    "scope": current_scope,
                    "host": current_host or "",
                    "name": path.name,
                    "path": path,
                }
            )
    return rows


def completion_doctor(
    name: str | None = None,
    *,
    scope: str | None = None,
    host: str | None = None,
    context: str | None = None,
) -> list[dict[str, Any]]:
    rows = completion_rows(scope=scope, host=host, context=context)
    if name:
        rows = [row for row in rows if row["name"] == name]
        if not rows:
            raise ValueError(f"Completion '{name}' not found")
    issues: list[dict[str, Any]] = []
    seen_compdef_targets: dict[tuple[str, str, str], str] = {}
    renderer_ids = registered_renderer_ids()
    for row in rows:
        problems: list[str] = []
        entry = dict(row.get("entry", {}) or {})
        if not row["exists"]:
            problems.append("missing completion file")
        if row["exists"] and not row["compdef_targets"]:
            problems.append("missing #compdef header")
        if row["target_name"] not in row["compdef_targets"]:
            problems.append("compdef header does not include target_name")
        if row["kind"] != "zsh" and row["path"].name.startswith("_"):
            problems.append("zsh-style source filename used by non-zsh completion")
        generated_by = str(entry.get("generated_by", "") or "").strip()
        if (generated_by) and (
            generated_by not in renderer_ids
            and generated_by not in LEGACY_GENERIC_RENDERER_IDS
        ):
            problems.append("generated_by is not a registered renderer id")
        if row["exists"]:
            expected_text = (
                render_completion(row["name"], entry) if generated_by else ""
            )
            if expected_text:
                try:
                    live_text = Path(row["path"]).read_text(encoding="utf-8")
                except OSError:
                    live_text = ""
                if live_text != expected_text:
                    problems.append("generated completion file is stale")
        for target in row["compdef_targets"]:
            key = (row["scope"], row["host"], target)
            previous = seen_compdef_targets.get(key)
            if previous is not None and previous != row["name"]:
                problems.append(
                    f"duplicate #compdef target '{target}' also owned by {previous}"
                )
            else:
                seen_compdef_targets[key] = row["name"]
        issues.append(
            {
                "name": row["name"],
                "scope": row["scope"],
                "host": row["host"],
                "target_name": row["target_name"],
                "binary": row["binary"],
                "problems": problems,
            }
        )
    return issues
