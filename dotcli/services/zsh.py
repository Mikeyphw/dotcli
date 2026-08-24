"""Service boundary for zsh operations."""

from __future__ import annotations

import builtins
import subprocess
from typing import Any, Callable, TypeVar

from dotcli.errors import (
    ExternalServiceError,
    NotFoundError,
    PermissionError,
    ValidationError,
)
from dotcli import zsh as legacy_zsh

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


def _validate_host_context(host: str, context: str) -> tuple[str, str]:
    if not host:
        raise ValidationError("host is required")
    if not context:
        raise ValidationError("context is required")
    return host, context


def _require_text(value: str | None, field: str) -> str:
    if value is None:
        raise ValidationError(f"{field} is required")
    text = str(value).strip()
    if not text:
        raise ValidationError(f"{field} is required")
    return text


def render_zsh(host: str, *, dry_run: bool = False, context: str) -> dict[str, str]:
    host, context = _validate_host_context(host, context)
    return _map_legacy_errors(
        legacy_zsh.render_zsh, host, dry_run=dry_run, context=context
    )


def zsh_doctor(host: str, context: str):
    host, context = _validate_host_context(host, context)
    return _map_legacy_errors(legacy_zsh.zsh_doctor, host, context)


def source_order(host: str, context: str):
    host, context = _validate_host_context(host, context)
    return _map_legacy_errors(legacy_zsh.source_order, host, context)


def zsh_files(host: str, context: str):
    host, context = _validate_host_context(host, context)
    return _map_legacy_errors(legacy_zsh.zsh_files, host, context)


def zsh_missing(host: str, context: str):
    host, context = _validate_host_context(host, context)
    return _map_legacy_errors(legacy_zsh.zsh_missing, host, context)


def zsh_unused(host: str, context: str):
    host, context = _validate_host_context(host, context)
    return _map_legacy_errors(legacy_zsh.zsh_unused, host, context)


def zsh_overrides(host: str, context: str):
    host, context = _validate_host_context(host, context)
    return _map_legacy_errors(legacy_zsh.zsh_overrides, host, context)


def zsh_phases(host: str, context: str):
    host, context = _validate_host_context(host, context)
    return _map_legacy_errors(legacy_zsh.zsh_phases, host, context)


def zsh_why(host: str, context: str, item: str):
    host, context = _validate_host_context(host, context)
    item = _require_text(item, "item")
    return _map_legacy_errors(legacy_zsh.zsh_why, host, context, item)


def startup_trace(host: str, context: str):
    host, context = _validate_host_context(host, context)
    return _map_legacy_errors(legacy_zsh.startup_trace, host, context)


def source_rows(host: str, context: str):
    host, context = _validate_host_context(host, context)
    return _map_legacy_errors(legacy_zsh.source_rows, host, context)


def startup_plan(host: str, context: str):
    host, context = _validate_host_context(host, context)
    return _map_legacy_errors(legacy_zsh.startup_plan, host, context)


def startup_why(host: str, context: str, item: str):
    host, context = _validate_host_context(host, context)
    item = _require_text(item, "item")
    return _map_legacy_errors(legacy_zsh.startup_why, host, context, item)


def startup_doctor(host: str, context: str):
    host, context = _validate_host_context(host, context)
    return _map_legacy_errors(legacy_zsh.startup_doctor, host, context)


def tool_rows(host: str | None = None, context: str = "user"):
    resolved_host = host or legacy_zsh.get_host()
    return _map_legacy_errors(legacy_zsh.tool_rows, resolved_host, context)


def tool_doctor(
    name: str | None = None, host: str | None = None, context: str = "user"
):
    resolved_host = host or legacy_zsh.get_host()
    return _map_legacy_errors(legacy_zsh.tool_doctor, name, resolved_host, context)


def sync_tool_init(host: str | None = None, context: str | None = None):
    resolved_host = host or legacy_zsh.get_host()
    return _map_legacy_errors(legacy_zsh.sync_tool_init, resolved_host, context)


def set_tool_enabled(
    name: str,
    enabled: bool | None = None,
    toggle: bool = False,
    host: str | None = None,
    context: str | None = None,
):
    return _map_legacy_errors(
        legacy_zsh.set_tool_enabled,
        _require_text(name, "name"),
        enabled=enabled,
        toggle=toggle,
        host=host,
        context=context,
    )


def run_tool_lifecycle(name: str, action: str):
    return _map_legacy_errors(legacy_zsh.run_tool_lifecycle, name, action)


def set_source_order(
    logical_name: str, order: int, scope_host: str | None = None
) -> dict[str, Any]:
    logical_name = _require_text(logical_name, "logical_name")
    return _map_legacy_errors(
        legacy_zsh.set_source_order, logical_name, order, scope_host=scope_host
    )


def set_source_phase(
    logical_name: str, phase: str, scope_host: str | None = None
) -> dict[str, Any]:
    logical_name = _require_text(logical_name, "logical_name")
    phase = _require_text(phase, "phase")
    return _map_legacy_errors(
        legacy_zsh.set_source_phase, logical_name, phase, scope_host=scope_host
    )


def move_source(
    logical_name: str,
    *,
    before: str | None = None,
    after: str | None = None,
    scope_host: str | None = None,
) -> dict[str, Any]:
    logical_name = _require_text(logical_name, "logical_name")
    return _map_legacy_errors(
        legacy_zsh.move_source,
        logical_name,
        before=before,
        after=after,
        scope_host=scope_host,
    )


def normalize_sources(*, write_filename_prefixes: bool = False) -> list[dict[str, Any]]:
    return _map_legacy_errors(
        legacy_zsh.normalize_sources, write_filename_prefixes=write_filename_prefixes
    )


def add_plugin(
    plugin_name: str,
    *,
    group: str | None = None,
    phase: str | None = None,
    host: str | None = None,
    order: int | None = None,
    before: str | None = None,
    after: str | None = None,
) -> dict[str, Any]:
    plugin_name = _require_text(plugin_name, "plugin_name")
    return _map_legacy_errors(
        legacy_zsh.add_plugin,
        plugin_name,
        group=group,
        phase=phase,
        host=host,
        order=order,
        before=before,
        after=after,
    )


def remove_plugin(
    plugin_name: str,
    *,
    group: str | None = None,
    host: str | None = None,
    context: str | None = None,
) -> dict[str, Any]:
    plugin_name = _require_text(plugin_name, "plugin_name")
    kwargs: dict[str, Any] = {}
    if group is not None:
        kwargs["group"] = group
    if host is not None:
        kwargs["host"] = host
    if context is not None:
        kwargs["context"] = context
    return _map_legacy_errors(legacy_zsh.remove_plugin, plugin_name, **kwargs)


def move_plugin(
    plugin_name: str,
    *,
    destination_group: str | None = None,
    source_group: str | None = None,
    before: str | None = None,
    after: str | None = None,
) -> dict[str, Any]:
    plugin_name = _require_text(plugin_name, "plugin_name")
    return _map_legacy_errors(
        legacy_zsh.move_plugin,
        plugin_name,
        destination_group=destination_group,
        source_group=source_group,
        before=before,
        after=after,
    )


def set_plugin_enabled(
    plugin_name: str,
    enabled: bool | None = None,
    toggle: bool = False,
    group: str | None = None,
    host: str | None = None,
    context: str | None = None,
) -> dict[str, Any]:
    plugin_name = _require_text(plugin_name, "plugin_name")
    return _map_legacy_errors(
        legacy_zsh.set_plugin_enabled,
        plugin_name,
        enabled=enabled,
        toggle=toggle,
        group=group,
        host=host,
        context=context,
    )


def set_plugin_lazy(
    plugin_name: str, wait: int, *, group: str | None = None
) -> dict[str, Any]:
    plugin_name = _require_text(plugin_name, "plugin_name")
    return _map_legacy_errors(
        legacy_zsh.set_plugin_lazy, plugin_name, wait, group=group
    )


def set_plugin_lucid(
    plugin_name: str, enabled: bool, *, group: str | None = None
) -> dict[str, Any]:
    plugin_name = _require_text(plugin_name, "plugin_name")
    return _map_legacy_errors(
        legacy_zsh.set_plugin_lucid, plugin_name, enabled, group=group
    )


def set_plugin_phase(
    plugin_name: str, phase: str, *, group: str | None = None
) -> dict[str, Any]:
    plugin_name = _require_text(plugin_name, "plugin_name")
    phase = _require_text(phase, "phase")
    return _map_legacy_errors(
        legacy_zsh.set_plugin_phase, plugin_name, phase, group=group
    )


def set_plugin_order(
    plugin_name: str, order: int, *, group: str | None = None
) -> dict[str, Any]:
    plugin_name = _require_text(plugin_name, "plugin_name")
    return _map_legacy_errors(
        legacy_zsh.set_plugin_order, plugin_name, order, group=group
    )


def set_plugins_enabled_by_pattern(
    pattern: str,
    *,
    enabled: bool | None = None,
    toggle: bool = False,
    host: str | None = None,
    context: str | None = None,
    group: str | None = None,
) -> list[dict[str, Any]]:
    pattern = _require_text(pattern, "pattern")
    return _map_legacy_errors(
        legacy_zsh.set_plugins_enabled_by_pattern,
        pattern,
        enabled=enabled,
        toggle=toggle,
        host=host,
        context=context,
        group=group,
    )


def remove_plugins_by_pattern(
    pattern: str, *, group: str | None = None
) -> list[dict[str, Any]]:
    pattern = _require_text(pattern, "pattern")
    return _map_legacy_errors(
        legacy_zsh.remove_plugins_by_pattern, pattern, group=group
    )


def add_group(
    group_name: str,
    *,
    phase: str | None = None,
    description: str | None = None,
    order: int | None = None,
) -> dict[str, Any]:
    group_name = _require_text(group_name, "group_name")
    return _map_legacy_errors(
        legacy_zsh.add_group,
        group_name,
        phase=phase,
        description=description,
        order=order,
    )


def rename_group(group_name: str, new_name: str) -> dict[str, Any]:
    group_name = _require_text(group_name, "group_name")
    new_name = _require_text(new_name, "new_name")
    return _map_legacy_errors(legacy_zsh.rename_group, group_name, new_name)


def remove_group(
    group_name: str,
    *,
    replacement_default: str | None = None,
    host: str | None = None,
    context: str | None = None,
) -> dict[str, Any]:
    group_name = _require_text(group_name, "group_name")
    kwargs: dict[str, Any] = {}
    if replacement_default is not None:
        kwargs["replacement_default"] = replacement_default
    if host is not None:
        kwargs["host"] = host
    if context is not None:
        kwargs["context"] = context
    return _map_legacy_errors(legacy_zsh.remove_group, group_name, **kwargs)


def set_group_enabled(
    group_name: str,
    *,
    enabled: bool | None = None,
    toggle: bool = False,
    host: str | None = None,
    context: str | None = None,
) -> dict[str, Any]:
    group_name = _require_text(group_name, "group_name")
    return _map_legacy_errors(
        legacy_zsh.set_group_enabled,
        group_name,
        enabled=enabled,
        toggle=toggle,
        host=host,
        context=context,
    )


def set_group_order(group_name: str, order: int) -> dict[str, Any]:
    group_name = _require_text(group_name, "group_name")
    return _map_legacy_errors(legacy_zsh.set_group_order, group_name, order)


def set_mode(mode: str) -> dict[str, Any]:
    mode = _require_text(mode, "mode")
    return _map_legacy_errors(legacy_zsh.set_mode, mode)
