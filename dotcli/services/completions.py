"""Service boundary for completion asset operations."""

from __future__ import annotations

import builtins
import subprocess
from pathlib import Path
from typing import Any, Callable, TypeVar

from dotcli import completion_manager as legacy_completions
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


def load_completions_manifest(path: str | Path | None = None):
    return _map_legacy_errors(
        legacy_completions.load_completions_manifest,
        None if path is None else _require_path(path),
    )


def save_completions_manifest(
    data: dict[str, Any], path: str | Path | None = None
) -> None:
    return _map_legacy_errors(
        legacy_completions.save_completions_manifest,
        data,
        None if path is None else _require_path(path),
    )


def migrate_legacy_completion_assets():
    return _map_legacy_errors(legacy_completions.migrate_legacy_completion_assets)


def completion_rows():
    return _map_legacy_errors(legacy_completions.completion_rows)


def completion_names():
    return _map_legacy_errors(legacy_completions.completion_names)


def show_completion(name: str):
    return _map_legacy_errors(legacy_completions.show_completion, _require_name(name))


def find_completion_for_binary(
    binary_name: str,
    *,
    target_name: str,
    scope: str,
    host: str | None = None,
    context: str | None = None,
):
    return _map_legacy_errors(
        legacy_completions.find_completion_for_binary,
        _require_name(binary_name, "binary_name"),
        target_name=_require_name(target_name, "target_name"),
        scope=scope,
        host=host,
        context=context,
    )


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
):
    return _map_legacy_errors(
        legacy_completions.add_completion,
        _require_name(name),
        target_name=_require_name(target_name, "target_name"),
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


def remove_completion(name: str):
    return _map_legacy_errors(legacy_completions.remove_completion, _require_name(name))


def rename_completion(name: str, new_name: str):
    return _map_legacy_errors(
        legacy_completions.rename_completion,
        _require_name(name),
        _require_name(new_name, "new_name"),
    )


def move_completion(name: str, *, scope: str, host: str | None = None):
    return _map_legacy_errors(
        legacy_completions.move_completion,
        _require_name(name),
        scope=scope,
        host=host,
    )


def set_completion_enabled(
    name: str,
    *,
    enabled: bool | None = None,
    toggle: bool = False,
):
    return _map_legacy_errors(
        legacy_completions.set_completion_enabled,
        _require_name(name),
        enabled=enabled,
        toggle=toggle,
    )


def set_completions_enabled(
    names: list[str], *, enabled: bool | None = None, toggle: bool = False
):
    return _map_legacy_errors(
        legacy_completions.set_completions_enabled,
        [_require_name(name) for name in names],
        enabled=enabled,
        toggle=toggle,
    )


def relink_completion(
    name: str,
    *,
    target_name: str | None = None,
    binary: str | None = None,
    scope: str | None = None,
    host: str | None = None,
):
    return _map_legacy_errors(
        legacy_completions.relink_completion,
        _require_name(name),
        target_name=target_name,
        binary=binary,
        scope=scope,
        host=host,
    )


def generate_completion(name: str):
    return _map_legacy_errors(
        legacy_completions.generate_completion, _require_name(name)
    )


def edit_completion_targets(name: str):
    return _map_legacy_errors(
        legacy_completions.edit_completion_targets, _require_name(name)
    )


def completion_inventory():
    return _map_legacy_errors(legacy_completions.completion_inventory)


def completion_doctor(
    name: str | None = None,
    *,
    scope: str | None = None,
    host: str | None = None,
    context: str | None = None,
):
    normalized = None if name is None else _require_name(name)
    return _map_legacy_errors(
        legacy_completions.completion_doctor,
        normalized,
        scope=scope,
        host=host,
        context=context,
    )
