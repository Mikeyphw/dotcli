"""Service boundary for shell asset operations."""

from __future__ import annotations

import builtins
import subprocess
from pathlib import Path
from typing import Any, Callable, TypeVar

from dotcli import shell_assets as legacy_shell_assets
from dotcli.errors import (
    ExternalServiceError,
    NotFoundError,
    PermissionError,
    ValidationError,
)

T = TypeVar("T")
VALID_KINDS = {"alias", "env", "function"}
VALID_SCOPES = {"common", "pc-common", "host"}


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


def _require_kind(kind: str) -> str:
    text = str(kind or "").strip()
    if text not in VALID_KINDS:
        raise ValidationError(f"kind must be one of: {', '.join(sorted(VALID_KINDS))}")
    return text


def _require_text(value: str | None, field: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValidationError(f"{field} is required")
    return text


def _require_scope(value: str) -> str:
    text = str(value or "").strip()
    if text not in VALID_SCOPES:
        raise ValidationError(
            f"scope must be one of: {', '.join(sorted(VALID_SCOPES))}"
        )
    return text


def _optional_context(value: str | None, field: str) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        raise ValidationError(f"{field} cannot be empty")
    return text


def load_aliases_manifest(path: str | Path | None = None):
    return _map_legacy_errors(legacy_shell_assets.load_aliases_manifest, path)


def save_aliases_manifest(data: dict[str, Any], path: str | Path | None = None):
    return _map_legacy_errors(legacy_shell_assets.save_aliases_manifest, data, path)


def load_env_manifest(path: str | Path | None = None):
    return _map_legacy_errors(legacy_shell_assets.load_env_manifest, path)


def save_env_manifest(data: dict[str, Any], path: str | Path | None = None):
    return _map_legacy_errors(legacy_shell_assets.save_env_manifest, data, path)


def load_functions_manifest(path: str | Path | None = None):
    return _map_legacy_errors(legacy_shell_assets.load_functions_manifest, path)


def save_functions_manifest(data: dict[str, Any], path: str | Path | None = None):
    return _map_legacy_errors(legacy_shell_assets.save_functions_manifest, data, path)


def load_env_secrets(path: str | Path | None = None):
    return _map_legacy_errors(legacy_shell_assets.load_env_secrets, path)


def save_env_secrets(secrets: dict[str, Any], path: str | Path | None = None):
    return _map_legacy_errors(legacy_shell_assets.save_env_secrets, secrets, path)


def load_yaml_from_string(text: str):
    return _map_legacy_errors(legacy_shell_assets.load_yaml_from_string, text)


def manifest_path_for_kind(kind: str):
    return _map_legacy_errors(
        legacy_shell_assets.manifest_path_for_kind, _require_kind(kind)
    )


def alias_rows(host: str | None = None, context: str | None = None):
    return _map_legacy_errors(
        legacy_shell_assets.alias_rows,
        _optional_context(host, "host"),
        _optional_context(context, "context"),
    )


def env_rows(host: str | None = None, context: str | None = None):
    return _map_legacy_errors(
        legacy_shell_assets.env_rows,
        _optional_context(host, "host"),
        _optional_context(context, "context"),
    )


def function_rows(host: str | None = None, context: str | None = None):
    return _map_legacy_errors(
        legacy_shell_assets.function_rows,
        _optional_context(host, "host"),
        _optional_context(context, "context"),
    )


def render_shell_assets(host: str, context: str):
    return _map_legacy_errors(
        legacy_shell_assets.render_shell_assets,
        _require_text(host, "host"),
        _require_text(context, "context"),
    )


def migrate_shell_assets():
    return _map_legacy_errors(legacy_shell_assets.migrate_shell_assets)


def show_shell_asset(kind: str, key_or_name: str):
    return _map_legacy_errors(
        legacy_shell_assets.show_shell_asset,
        _require_kind(kind),
        _require_text(key_or_name, "key_or_name"),
    )


def shell_asset_editor_state(kind: str, key_or_name: str):
    return _map_legacy_errors(
        legacy_shell_assets.shell_asset_editor_state,
        _require_kind(kind),
        _require_text(key_or_name, "key_or_name"),
    )


def update_shell_asset_content(kind: str, key_or_name: str, content: str):
    return _map_legacy_errors(
        legacy_shell_assets.update_shell_asset_content,
        _require_kind(kind),
        _require_text(key_or_name, "key_or_name"),
        content,
    )


def add_shell_asset(
    kind: str,
    name: str,
    *,
    value: str = "",
    body: str = "",
    scope: str = "common",
    host: str | None = None,
    description: str = "",
    tags: list[str] | None = None,
    contexts: list[str] | None = None,
    export: bool = True,
    secret: bool = False,
    secret_ref: str | None = None,
):
    return _map_legacy_errors(
        legacy_shell_assets.add_shell_asset,
        _require_kind(kind),
        _require_text(name, "name"),
        value=value,
        body=body,
        scope=_require_scope(scope),
        host=host,
        description=description,
        tags=tags,
        contexts=contexts,
        export=export,
        secret=secret,
        secret_ref=secret_ref,
    )


def remove_shell_asset(kind: str, key_or_name: str):
    return _map_legacy_errors(
        legacy_shell_assets.remove_shell_asset,
        _require_kind(kind),
        _require_text(key_or_name, "key_or_name"),
    )


def rename_shell_asset(kind: str, key_or_name: str, new_name: str):
    return _map_legacy_errors(
        legacy_shell_assets.rename_shell_asset,
        _require_kind(kind),
        _require_text(key_or_name, "key_or_name"),
        _require_text(new_name, "new_name"),
    )


def move_shell_asset(
    kind: str,
    key_or_name: str,
    *,
    scope: str,
    host: str | None = None,
):
    return _map_legacy_errors(
        legacy_shell_assets.move_shell_asset,
        _require_kind(kind),
        _require_text(key_or_name, "key_or_name"),
        scope=_require_scope(scope),
        host=host,
    )


def set_shell_asset_enabled(
    kind: str,
    key_or_name: str,
    *,
    enabled: bool | None = None,
    toggle: bool = False,
):
    return _map_legacy_errors(
        legacy_shell_assets.set_shell_asset_enabled,
        _require_kind(kind),
        _require_text(key_or_name, "key_or_name"),
        enabled=enabled,
        toggle=toggle,
    )


def shell_asset_names(kind: str):
    return _map_legacy_errors(
        legacy_shell_assets.shell_asset_names, _require_kind(kind)
    )


def shell_asset_tags(kind: str):
    return _map_legacy_errors(legacy_shell_assets.shell_asset_tags, _require_kind(kind))


def alias_inventory():
    return _map_legacy_errors(legacy_shell_assets.alias_inventory)


def env_inventory():
    return _map_legacy_errors(legacy_shell_assets.env_inventory)


def function_inventory():
    return _map_legacy_errors(legacy_shell_assets.function_inventory)


def alias_doctor(host: str | None = None, context: str | None = None):
    return _map_legacy_errors(
        legacy_shell_assets.alias_doctor,
        _optional_context(host, "host"),
        _optional_context(context, "context"),
    )


def env_doctor(host: str | None = None, context: str | None = None):
    return _map_legacy_errors(
        legacy_shell_assets.env_doctor,
        _optional_context(host, "host"),
        _optional_context(context, "context"),
    )


def function_doctor(host: str | None = None, context: str | None = None):
    return _map_legacy_errors(
        legacy_shell_assets.function_doctor,
        _optional_context(host, "host"),
        _optional_context(context, "context"),
    )
