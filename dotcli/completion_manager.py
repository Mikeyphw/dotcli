from __future__ import annotations

import os
import re
import shutil
import subprocess
from copy import deepcopy
from pathlib import Path
from typing import Any

from .config_io import dump_yaml, load_yaml
from .config_validation import (
    format_config_error,
    validate_binaries_config,
    validate_completions_config,
)
from .host_resolution import get_host
from .invariants import confined_path, validate_host_id, validate_name_component
from .paths import DOTCLI_DIR, DOTFILES_DIR, binaries_file, completions_file

DEFAULT_COMPLETION_KINDS = ["zsh", "bash", "fish", "generated"]
COMPDEF_RE = re.compile(r"^\s*#compdef\s+(.+?)\s*$")
_LEGACY_MIGRATION_CACHE_KEY: (
    tuple[tuple[str, int, int], tuple[str, int, int]] | None
) = None
_COMPLETIONS_MANIFEST_CACHE: dict[tuple[str, int, int], dict[str, Any]] = {}
_COMPLETION_ROWS_CACHE: dict[
    tuple[tuple[str, int, int], str | None, str | None, str | None],
    list[dict[str, Any]],
] = {}


def _empty_manifest() -> dict[str, Any]:
    return {"completions": {}}


def _path_state(path: Path) -> tuple[str, int, int]:
    try:
        stat_result = path.stat()
    except OSError:
        return (str(path), -1, -1)
    return (str(path), stat_result.st_mtime_ns, stat_result.st_size)


def _invalidate_completion_caches() -> None:
    global _LEGACY_MIGRATION_CACHE_KEY
    _LEGACY_MIGRATION_CACHE_KEY = None
    _COMPLETIONS_MANIFEST_CACHE.clear()
    _COMPLETION_ROWS_CACHE.clear()


def load_completions_manifest(path: Path | None = None) -> dict[str, Any]:
    migrate_legacy_completion_assets()
    manifest_path = path or Path(completions_file())
    if not manifest_path.exists():
        return _empty_manifest()
    cache_key = _path_state(manifest_path)
    cached = _COMPLETIONS_MANIFEST_CACHE.get(cache_key)
    if cached is not None:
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
        return DOTFILES_DIR / "common" / "completions"
    if not host:
        raise ValueError("host scope requires a host name")
    return DOTFILES_DIR / validate_host_id(host) / "completions"


def _completion_file_name(target_name: str, kind: str = "zsh") -> str:
    base = f"_{target_name}"
    if kind == "zsh":
        return base
    return f"{base}.{kind}"


def _ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def _write_completion_stub(
    path: Path, command_name: str, aliases: list[str] | None = None
) -> None:
    if path.exists():
        return
    _ensure_parent(path)
    compdef_names = [command_name, *(aliases or [])]
    path.write_text(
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
        encoding="utf-8",
    )


def _entry_sort_key(item: tuple[str, dict[str, Any]]) -> tuple[str, str, str]:
    name, entry = item
    return (str(entry.get("scope", "common")), str(entry.get("host", "") or ""), name)


def _resolve_entry_path(entry: dict[str, Any]) -> Path:
    source_path = str(entry.get("source_path", "")).strip()
    if not source_path:
        raise ValueError("completion entry is missing source_path")
    return confined_path(DOTFILES_DIR, source_path, "completion source_path")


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


def migrate_legacy_completion_assets() -> None:
    global _LEGACY_MIGRATION_CACHE_KEY
    binaries_path = Path(binaries_file())
    completions_path = Path(completions_file())
    cache_key = (_path_state(binaries_path), _path_state(completions_path))
    if _LEGACY_MIGRATION_CACHE_KEY == cache_key:
        return
    if not binaries_path.exists():
        _LEGACY_MIGRATION_CACHE_KEY = cache_key
        return
    try:
        binaries_data = load_yaml(binaries_path)
        validate_binaries_config(binaries_data, binaries_path)
    except (OSError, RuntimeError, TypeError, ValueError):
        _LEGACY_MIGRATION_CACHE_KEY = cache_key
        return
    completions_data = _empty_manifest()
    if completions_path.exists():
        try:
            completions_data = load_yaml(completions_path)
            validate_completions_config(completions_data, completions_path)
        except (OSError, RuntimeError, TypeError, ValueError):
            completions_data = _empty_manifest()
    binaries = dict((binaries_data.get("binaries", {}) or {}))
    completions = dict((completions_data.get("completions", {}) or {}))
    changed = False
    for name, entry in list(binaries.items()):
        if not isinstance(entry, dict):
            continue
        completion = dict(entry.get("completion", {}) or {})
        asset_kind = str(entry.get("asset_kind", "binary") or "binary")
        if asset_kind == "completion_only":
            completion_name = name
            if completion_name not in completions:
                completions[completion_name] = {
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
                if not completions[completion_name]["host"]:
                    completions[completion_name].pop("host", None)
            binaries.pop(name, None)
            changed = True
            continue
        if not completion:
            continue
        completion_name = str(entry.get("completion_name", "") or name)
        if completion_name not in completions:
            completions[completion_name] = {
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
            if not completions[completion_name]["host"]:
                completions[completion_name].pop("host", None)
        entry["completion_name"] = completion_name
        entry.pop("completion", None)
        binaries[name] = entry
        changed = True
    if changed:
        binaries_data["binaries"] = binaries
        completions_data["completions"] = completions
        validate_binaries_config(binaries_data, binaries_path)
        validate_completions_config(completions_data, completions_path)
        dump_yaml(binaries_path, binaries_data)
        dump_yaml(completions_path, completions_data)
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
    data = load_completions_manifest()
    completions = data.setdefault("completions", {})
    if name in completions:
        raise ValueError(f"Completion '{name}' already exists")
    if scope == "host" and not host:
        host = get_host()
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
    completions[name] = entry
    save_completions_manifest(data)
    completion_path = _resolve_entry_path(entry)
    if not generated_by:
        _write_completion_stub(completion_path, target_name, aliases=aliases)
    return {"name": name, "path": completion_path}


def remove_completion(name: str) -> dict[str, Any]:
    data = load_completions_manifest()
    completions = data.setdefault("completions", {})
    entry = dict(completions.get(name) or {})
    if not entry:
        raise ValueError(f"Completion '{name}' not found")
    path = _resolve_entry_path(entry)
    if path.exists():
        path.unlink()
    completions.pop(name, None)
    save_completions_manifest(data)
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
    target_name = str(entry.get("target_name", name))
    kind = str(entry.get("kind", "zsh") or "zsh")
    new_path = path.with_name(_completion_file_name(target_name, kind))
    if path.exists() and path != new_path:
        path.rename(new_path)
    entry["source_path"] = str(new_path.relative_to(DOTFILES_DIR))
    completions.pop(name, None)
    completions[new_name] = entry
    save_completions_manifest(data)
    return {"name": name, "new_name": new_name, "path": new_path}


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
    _ensure_parent(target)
    if path.exists():
        shutil.move(str(path), str(target))
    entry["scope"] = scope
    entry["source_path"] = str(target.relative_to(DOTFILES_DIR))
    if scope == "host":
        entry["host"] = host
    else:
        entry.pop("host", None)
    completions[name] = entry
    save_completions_manifest(data)
    return {"name": name, "path": target, "scope": scope, "host": host or ""}


def set_completion_enabled(
    name: str, *, enabled: bool | None = None, toggle: bool = False
) -> dict[str, Any]:
    data = load_completions_manifest()
    entry = (data.setdefault("completions", {})).get(name)
    if not isinstance(entry, dict):
        raise ValueError(f"Completion '{name}' not found")
    current = bool(entry.get("enabled", True))
    entry["enabled"] = (not current) if toggle else bool(enabled)
    save_completions_manifest(data)
    return {"name": name, "enabled": bool(entry["enabled"])}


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
        raise ValueError(f"Completion '{name}' not found")
    old_path = _resolve_entry_path(entry)
    next_scope = scope or str(entry.get("scope", "common"))
    next_host = host if next_scope == "host" else None
    next_target = target_name or str(entry.get("target_name", name))
    next_kind = str(entry.get("kind", "zsh") or "zsh")
    new_path = _completion_root(next_scope, next_host) / _completion_file_name(
        next_target, next_kind
    )
    if old_path.exists() and old_path != new_path:
        _ensure_parent(new_path)
        shutil.move(str(old_path), str(new_path))
    entry["scope"] = next_scope
    entry["target_name"] = next_target
    entry["source_path"] = str(new_path.relative_to(DOTFILES_DIR))
    if binary:
        entry["binary"] = binary
    elif binary == "":
        entry.pop("binary", None)
    if next_scope == "host" and next_host:
        entry["host"] = next_host
    else:
        entry.pop("host", None)
    data["completions"][name] = entry
    save_completions_manifest(data)
    return {
        "name": name,
        "path": new_path,
        "target_name": next_target,
        "scope": next_scope,
        "host": next_host or "",
    }


def generate_completion(name: str) -> dict[str, Any]:
    info = show_completion(name)
    entry = info["entry"]
    generated_by = str(entry.get("generated_by", "")).strip()
    if not generated_by:
        raise ValueError(f"Completion '{name}' does not define generated_by")
    path = _resolve_entry_path(entry)
    _ensure_parent(path)
    result = subprocess.run(
        generated_by, shell=True, text=True, capture_output=True, check=True
    )
    path.write_text(result.stdout, encoding="utf-8")
    return {"name": name, "path": path}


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
                for path in DOTFILES_DIR.iterdir()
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
    name: str | None = None, *, host: str | None = None, context: str | None = None
) -> list[dict[str, Any]]:
    rows = completion_rows(host=host, context=context)
    if name:
        rows = [row for row in rows if row["name"] == name]
        if not rows:
            raise ValueError(f"Completion '{name}' not found")
    issues: list[dict[str, Any]] = []
    for row in rows:
        problems: list[str] = []
        if not row["exists"]:
            problems.append("missing completion file")
        if row["exists"] and not row["compdef_targets"]:
            problems.append("missing #compdef header")
        if row["target_name"] not in row["compdef_targets"]:
            problems.append("compdef header does not include target_name")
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
