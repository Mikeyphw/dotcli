"""Service boundary for binary asset operations."""

from __future__ import annotations

import builtins
import subprocess
from pathlib import Path
from typing import Any, Callable, TypeVar

from dotcli import bin_manager as legacy_bins
from dotcli.errors import (
    ExternalServiceError,
    NotFoundError,
    PermissionError,
    ValidationError,
)

T = TypeVar("T")


def _map_legacy_errors(func: Callable[..., T], *args: Any, **kwargs: Any) -> T:
    try:
        return func(*args, **kwargs)
    except FileNotFoundError as exc:
        raise NotFoundError(str(exc)) from exc
    except builtins.PermissionError as exc:
        raise PermissionError(str(exc)) from exc
    except subprocess.CalledProcessError as exc:
        raise ExternalServiceError(str(exc)) from exc
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc


def _require_name(name: str | None, field: str = "name") -> str:
    text = str(name or "").strip()
    if not text:
        raise ValidationError(f"{field} is required")
    return text


def _require_path(path: str | Path | None, field: str = "path") -> Path:
    if path is None or (isinstance(path, str) and not path.strip()):
        raise ValidationError(f"{field} is required")
    return Path(path)


def load_binaries_manifest(path: str | Path | None = None):
    return _map_legacy_errors(
        legacy_bins.load_binaries_manifest,
        None if path is None else _require_path(path),
    )


def save_binaries_manifest(
    data: dict[str, Any], path: str | Path | None = None
) -> None:
    return _map_legacy_errors(
        legacy_bins.save_binaries_manifest,
        data,
        None if path is None else _require_path(path),
    )


def backup_binary(name: str, *, include_git_safety: bool = False):
    return _map_legacy_errors(
        legacy_bins.backup_binary,
        _require_name(name),
        include_git_safety=include_git_safety,
    )


def restore_binary(name: str, backup_path: str | Path | None = None):
    return _map_legacy_errors(
        legacy_bins.restore_binary,
        _require_name(name),
        None if backup_path is None else _require_path(backup_path, "backup_path"),
    )


def binary_rows():
    return _map_legacy_errors(legacy_bins.binary_rows)


def inventory_rows():
    return _map_legacy_errors(legacy_bins.inventory_rows)


def show_binary(name: str):
    return _map_legacy_errors(legacy_bins.show_binary, _require_name(name))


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
):
    return _map_legacy_errors(
        legacy_bins.add_binary,
        _require_name(name),
        scope=scope,
        host=host,
        description=description,
        kind=kind,
        interpreter=interpreter,
        with_completion=with_completion,
        completion_kind=completion_kind,
        generated_by=generated_by,
        tags=tags,
    )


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
):
    return _map_legacy_errors(
        legacy_bins.add_completion_only,
        _require_name(name),
        target_name=_require_name(target_name, "target_name"),
        completion_path=str(_require_path(completion_path, "completion_path")),
        scope=scope,
        host=host,
        aliases=aliases,
        description=description,
        tags=tags,
        completion_kind=completion_kind,
    )


def import_binary(
    path: str | Path,
    *,
    name: str | None = None,
    description: str = "",
    tags: list[str] | None = None,
):
    return _map_legacy_errors(
        legacy_bins.import_binary,
        _require_path(path),
        name=None if name is None else _require_name(name),
        description=description,
        tags=tags,
    )


def remove_binary(name: str):
    return _map_legacy_errors(legacy_bins.remove_binary, _require_name(name))


def rename_binary(name: str, new_name: str):
    return _map_legacy_errors(
        legacy_bins.rename_binary,
        _require_name(name),
        _require_name(new_name, "new_name"),
    )


def move_binary(name: str, *, scope: str, host: str | None = None):
    return _map_legacy_errors(
        legacy_bins.move_binary,
        _require_name(name),
        scope=scope,
        host=host,
    )


def set_binary_enabled(name: str, enabled: bool | None = None, toggle: bool = False):
    return _map_legacy_errors(
        legacy_bins.set_binary_enabled,
        _require_name(name),
        enabled,
        toggle,
    )


def set_binaries_enabled(
    names: list[str], enabled: bool | None = None, toggle: bool = False
):
    return _map_legacy_errors(
        legacy_bins.set_binaries_enabled,
        [_require_name(name) for name in names],
        enabled,
        toggle,
    )


def sync_completion(name: str, *, write_stub: bool = False):
    return _map_legacy_errors(
        legacy_bins.sync_completion,
        _require_name(name),
        write_stub=write_stub,
    )


def generate_completion(name: str):
    return _map_legacy_errors(legacy_bins.generate_completion, _require_name(name))


def binary_doctor(name: str | None = None):
    if name is None:
        return _map_legacy_errors(legacy_bins.binary_doctor, None)
    return _map_legacy_errors(legacy_bins.binary_doctor, _require_name(name))


def edit_binary_targets(name: str, *, completion: bool = False):
    return _map_legacy_errors(
        legacy_bins.edit_binary_targets,
        _require_name(name),
        completion=completion,
    )


def binary_names():
    return _map_legacy_errors(legacy_bins.binary_names)


def binary_tags():
    return _map_legacy_errors(legacy_bins.binary_tags)
