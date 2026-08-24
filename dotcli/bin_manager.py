from __future__ import annotations

import os
import re
import shlex
import shutil
import stat
import subprocess
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config_io import dump_yaml, load_yaml
from .config_validation import format_config_error, validate_binaries_config
from .completion_manager import (
    add_completion,
    completion_doctor as completion_asset_doctor,
    completion_inventory,
    completion_rows as managed_completion_rows,
    edit_completion_targets,
    find_completion_for_binary,
    generate_completion as generate_managed_completion,
    move_completion,
    remove_completion,
    rename_completion,
    relink_completion,
    set_completion_enabled,
)
from .host_resolution import get_host
from .invariants import confined_path, validate_host_id, validate_name_component
from .paths import DOTCLI_DIR, DOTFILES_DIR, HOME_DIR, backup_dir, binaries_file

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
DEFAULT_COMPLETION_KINDS = ["zsh", "bash", "fish", "generated"]
IGNORED_BIN_SUFFIXES = {".md", ".markdown", ".txt"}


def _empty_binaries_manifest() -> dict[str, Any]:
    return {"binaries": {}}


def _default_binaries_manifest_path() -> Path:
    return Path(binaries_file())


def load_binaries_manifest(path: Path | None = None) -> dict[str, Any]:
    manifest_path = path or _default_binaries_manifest_path()
    if not manifest_path.exists():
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
        return DOTFILES_DIR / "common" / "bin"
    if not host:
        raise ValueError("host scope requires a host name")
    return DOTFILES_DIR / validate_host_id(host) / "bin"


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
            relative_paths.append(str(path.relative_to(DOTCLI_DIR)))
        except ValueError:
            continue
    if not relative_paths:
        return "unknown"
    result = subprocess.run(
        ["git", "status", "--short", "--", *relative_paths],
        cwd=DOTCLI_DIR,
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
    return confined_path(DOTFILES_DIR, source_path, "binary source_path")


def _resolve_completion_path(entry: dict[str, Any]) -> Path | None:
    completion = dict(entry.get("completion", {}) or {})
    path = str(completion.get("path", "")).strip()
    if not path:
        return None
    return confined_path(DOTFILES_DIR, path, "binary completion path")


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
    path.parent.mkdir(parents=True, exist_ok=True)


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
    _ensure_target_parent(path)
    path.write_text(content, encoding="utf-8")
    current_mode = path.stat().st_mode
    path.chmod(current_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _write_completion_stub(path: Path, command_name: str) -> None:
    if path.exists():
        return
    _ensure_target_parent(path)
    path.write_text(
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
        encoding="utf-8",
    )


def _completion_status(
    name: str, entry: dict[str, Any], binary_path: Path
) -> tuple[str, Path | None]:
    target_name = str(entry.get("target_name") or binary_path.name)
    scope = str(entry.get("scope", "common"))
    host = str(entry.get("host", "") or "")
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


def _safe_copy(path: Path, destination: Path) -> None:
    if not path.exists():
        return
    _ensure_target_parent(destination)
    shutil.copy2(path, destination)


def _repo_is_clean() -> bool:
    result = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=DOTCLI_DIR,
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
    branch_name = f"bin-backup/{name}-{_timestamp().lower()}"
    subprocess.run(["git", "branch", branch_name, "HEAD"], cwd=DOTCLI_DIR, check=True)
    return branch_name


def _copy_manifest_snapshot(backup_path: Path) -> None:
    manifest_path = _default_binaries_manifest_path()
    if manifest_path.exists():
        _safe_copy(manifest_path, backup_path / "binaries.yaml")


def backup_binary(name: str, *, include_git_safety: bool = False) -> dict[str, Any]:
    entry = dict(load_binaries_manifest().setdefault("binaries", {}).get(name) or {})
    if not entry:
        raise ValueError(f"Binary '{name}' not found")
    timestamp = _timestamp()
    backup_path = _backup_root_for_name(name) / timestamp
    backup_path.mkdir(parents=True, exist_ok=True)
    binary_path = (
        None if _asset_kind(entry) == "completion_only" else _resolve_entry_path(entry)
    )
    completion_name = str(entry.get("completion_name", "") or "")
    completion_path = None
    if completion_name:
        try:
            completion_path = edit_completion_targets(completion_name)[0]
        except (ValueError, IndexError):
            completion_path = None
    if binary_path is not None:
        _safe_copy(binary_path, backup_path / "bin" / binary_path.name)
    if completion_path is not None:
        _safe_copy(completion_path, backup_path / "completion" / completion_path.name)
    _copy_manifest_snapshot(backup_path)
    metadata = {
        "name": name,
        "timestamp": timestamp,
        "source_path": str(entry.get("source_path", "")),
        "completion_path": str(entry.get("completion", {}).get("path", "")),
    }
    if include_git_safety:
        metadata["git_safety_ref"] = _create_git_safety_branch(name)
    dump_yaml(backup_path / "metadata.yaml", metadata)
    data = load_binaries_manifest()
    manifest_entry = data.setdefault("binaries", {}).get(name)
    if isinstance(manifest_entry, dict):
        manifest_entry.setdefault("backup", {})
        manifest_entry["backup"]["local"] = str(backup_path)
        if metadata.get("git_safety_ref"):
            manifest_entry["backup"]["git_safety_ref"] = metadata["git_safety_ref"]
        save_binaries_manifest(data)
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


def restore_binary(name: str, backup_path: Path | None = None) -> dict[str, Any]:
    source_backup = backup_path or _latest_backup(name)
    if source_backup is None or not source_backup.exists():
        raise ValueError(f"No backup found for '{name}'")
    metadata = load_yaml(source_backup / "metadata.yaml")
    manifest_snapshot = source_backup / "binaries.yaml"
    if manifest_snapshot.exists():
        data = load_yaml(manifest_snapshot)
        binaries = dict(data.get("binaries", {}) or {})
        entry = deepcopy(binaries.get(name))
        if isinstance(entry, dict):
            current = load_binaries_manifest()
            current.setdefault("binaries", {})[name] = entry
            save_binaries_manifest(current)
    entry = show_binary(name)["entry"]
    binary_path = (
        None if _asset_kind(entry) == "completion_only" else _resolve_entry_path(entry)
    )
    completion_name = str(entry.get("completion_name", "") or "")
    completion_path = None
    if completion_name:
        try:
            completion_path = edit_completion_targets(completion_name)[0]
        except (ValueError, IndexError):
            completion_path = None
    backed_bin = (
        source_backup
        / "bin"
        / Path(
            str(metadata.get("source_path", binary_path.name if binary_path else ""))
        ).name
    )
    if binary_path is not None and backed_bin.exists():
        _ensure_target_parent(binary_path)
        shutil.copy2(backed_bin, binary_path)
    if completion_path is not None:
        backed_completion = (
            source_backup
            / "completion"
            / Path(str(metadata.get("completion_path", completion_path.name))).name
        )
        if backed_completion.exists():
            _ensure_target_parent(completion_path)
            shutil.copy2(backed_completion, completion_path)
    return {"name": name, "backup_path": source_backup}


def _entry_row(
    name: str, entry: dict[str, Any], *, include_git_status: bool = False
) -> dict[str, Any]:
    if _asset_kind(entry) == "completion_only":
        return _completion_only_row(name, entry, include_git_status=include_git_status)
    binary_path = _resolve_entry_path(entry)
    target_name = str(entry.get("target_name") or binary_path.name)
    completion_status, completion_path = _completion_status(name, entry, binary_path)
    paired = find_completion_for_binary(
        name,
        target_name=target_name,
        scope=str(entry.get("scope", "common")),
        host=str(entry.get("host", "") or "") or None,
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
    rows = [
        _entry_row(name, entry, include_git_status=include_git_status)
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
                        str(item_path.relative_to(DOTFILES_DIR)) if item_path else ""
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
                for path in DOTFILES_DIR.iterdir()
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
    shadow_keys = {
        (row["host"], row["name"])
        for row in shadows
        if row.get("host")
    }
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
    data = load_binaries_manifest()
    binaries = data.setdefault("binaries", {})
    if name in binaries:
        raise ValueError(f"Binary '{name}' already exists")
    if scope == "host" and not host:
        host = get_host()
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
    binaries[name] = entry
    save_binaries_manifest(data)
    binary_path = _resolve_entry_path(entry)
    _write_script_template(binary_path, interpreter=interpreter)
    completion_path = None
    completion_name = ""
    if with_completion or generated_by:
        completion_name = name
        completion_result = add_completion(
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
        completion_path = completion_result["path"]
        data = load_binaries_manifest()
        binary_entry = dict((data.get("binaries", {}) or {}).get(name) or {})
        if binary_entry:
            binary_entry["completion_name"] = completion_name
            data.setdefault("binaries", {})[name] = binary_entry
            save_binaries_manifest(data)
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
        relative = resolved.relative_to(DOTFILES_DIR)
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
    save_binaries_manifest(data)
    return {"name": entry_name, "path": resolved}


def _remove_paths(entry: dict[str, Any]) -> dict[str, Path | None]:
    binary_path = (
        None if _asset_kind(entry) == "completion_only" else _resolve_entry_path(entry)
    )
    completion_name = str(entry.get("completion_name", "") or "")
    completion_path = None
    if binary_path is not None and binary_path.exists():
        binary_path.unlink()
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
    entry = dict(binaries.get(name) or {})
    if not entry:
        raise ValueError(f"Binary '{name}' not found")
    backup = backup_binary(name, include_git_safety=True)
    removed_paths = _remove_paths(entry)
    binaries.pop(name)
    save_binaries_manifest(data)
    return {"name": name, **removed_paths, **backup}


def rename_binary(name: str, new_name: str) -> dict[str, Any]:
    name = validate_name_component(name, "binary name")
    new_name = validate_name_component(new_name, "new binary name")
    data = load_binaries_manifest()
    binaries = data.setdefault("binaries", {})
    entry = dict(binaries.get(name) or {})
    if not entry:
        raise ValueError(f"Binary '{name}' not found")
    if new_name in binaries:
        raise ValueError(f"Binary '{new_name}' already exists")
    backup = backup_binary(name, include_git_safety=True)
    binary_path = _resolve_entry_path(entry)
    new_binary_path = binary_path.with_name(new_name)
    if binary_path.exists():
        binary_path.rename(new_binary_path)
    completion_name = str(entry.get("completion_name", "") or "")
    if completion_name:
        relink_completion(completion_name, target_name=new_name, binary=new_name)
    source_rel = Path(str(entry.get("source_path", "")))
    entry["source_path"] = str(source_rel.with_name(new_name))
    entry["target_name"] = new_name
    binaries.pop(name)
    binaries[new_name] = entry
    save_binaries_manifest(data)
    return {"name": name, "new_name": new_name, **backup}


def move_binary(name: str, *, scope: str, host: str | None = None) -> dict[str, Any]:
    data = load_binaries_manifest()
    binaries = data.setdefault("binaries", {})
    entry = dict(binaries.get(name) or {})
    if not entry:
        raise ValueError(f"Binary '{name}' not found")
    if scope == "host" and not host:
        raise ValueError("moving to host scope requires --for-host")
    backup = backup_binary(name, include_git_safety=True)
    current_binary_path = _resolve_entry_path(entry)
    target_binary_path = (
        _binary_root(scope, host) / Path(str(entry.get("target_name", name))).name
    )
    _ensure_target_parent(target_binary_path)
    if current_binary_path.exists():
        shutil.move(str(current_binary_path), str(target_binary_path))
    entry["scope"] = scope
    if scope == "host":
        entry["host"] = host
    else:
        entry.pop("host", None)
    entry["source_path"] = str(target_binary_path.relative_to(DOTFILES_DIR))
    completion_name = str(entry.get("completion_name", "") or "")
    if completion_name:
        move_completion(completion_name, scope=scope, host=host)
    binaries[name] = entry
    save_binaries_manifest(data)
    return {"name": name, "scope": scope, "host": host or "", **backup}


def set_binary_enabled(
    name: str, enabled: bool | None = None, toggle: bool = False
) -> dict[str, Any]:
    data = load_binaries_manifest()
    binaries = data.setdefault("binaries", {})
    entry = binaries.get(name)
    if not isinstance(entry, dict):
        raise ValueError(f"Binary '{name}' not found")
    current = bool(entry.get("enabled", True))
    entry["enabled"] = (not current) if toggle else bool(enabled)
    save_binaries_manifest(data)
    return {"name": name, "enabled": bool(entry["enabled"])}


def sync_completion(name: str, *, write_stub: bool = False) -> dict[str, Any]:
    raise ValueError(
        "bin sync-completion was replaced by `dotcli completion add|edit|move`"
    )


def generate_completion(name: str) -> dict[str, Any]:
    info = show_binary(name)
    entry = info["entry"]
    completion_name = str(entry.get("completion_name", "") or name)
    return generate_managed_completion(completion_name)


def binary_doctor(name: str | None = None) -> list[dict[str, Any]]:
    rows = binary_rows(include_git_status=True)
    if name:
        rows = [row for row in rows if row["name"] == name]
        if not rows:
            raise ValueError(f"Binary '{name}' not found")
    issues: list[dict[str, Any]] = []
    duplicates = {row["name"] for row in inventory_rows(kind="shadow-map")}
    for row in rows:
        problems: list[str] = []
        if row["asset_kind"] == "binary" and not row["exists"]:
            problems.append("missing binary file")
        if row["kind"] in {"script", "wrapper"} and not row["executable"]:
            if row["asset_kind"] == "binary":
                problems.append("binary is not executable")
        if row["completion_enabled"] and row["completion_status"] == "missing":
            problems.append("completion metadata exists but file is missing")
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
                "git_status": row["git_status"],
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
