"""Capability policy for managed binary/script payloads."""

from __future__ import annotations

import importlib.util
import shutil
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from dotcli.runtime_context import runtime_path

from .config_io import load_yaml
from .config_validation import _require_document_type, validate_capabilities_config
from .paths import DOTFILES_DIR


@dataclass(frozen=True)
class CapabilityPolicy:
    required_commands: tuple[str, ...] = ()
    optional_commands: tuple[str, ...] = ()
    required_python: tuple[str, ...] = ()
    commands_by_mode: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    source: str = ""


def capabilities_file() -> Path:
    return runtime_path("dotfiles", DOTFILES_DIR) / "bin" / "script-capabilities.yaml"


def load_capabilities(path: Path | None = None) -> dict[str, Any]:
    file_path = path or capabilities_file()
    data = load_yaml(file_path)
    validate_capabilities_config(data, file_path)
    if not data:
        return {"assets": {}, "python_packages": {}, "policy": {}}
    _require_document_type(
        isinstance(data, dict), f"Capability inventory must be a mapping: {file_path}"
    )
    assets = data.setdefault("assets", {})
    _require_document_type(
        isinstance(assets, dict),
        f"Capability inventory assets must be a mapping: {file_path}",
    )
    return dict(data)


def _as_tuple(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,)
    if isinstance(value, Iterable):
        return tuple(str(item) for item in value if str(item))
    return ()


def _entry_source_names(name: str, entry: Mapping[str, Any]) -> tuple[str, ...]:
    names = [name]
    target = str(entry.get("target_name", "") or "")
    if target:
        names.append(target)
    source = str(entry.get("source_path", "") or "")
    if source:
        names.append(Path(source).name)
    return tuple(dict.fromkeys(names))


def _commands_by_mode(entry: Mapping[str, Any], key: str) -> dict[str, tuple[str, ...]]:
    raw = entry.get(key) or {}
    if not isinstance(raw, Mapping):
        return {}
    return {str(mode): _as_tuple(commands) for mode, commands in raw.items()}


def capability_policy_for(
    name: str,
    entry: Mapping[str, Any],
    *,
    inventory: Mapping[str, Any] | None = None,
) -> CapabilityPolicy:
    """Return the effective capability policy for one binary manifest entry."""
    if inventory is None:
        inventory = load_capabilities()
    else:
        validate_capabilities_config(dict(inventory), Path("capability-inventory"))
    assets = inventory.get("assets", {}) if isinstance(inventory, Mapping) else {}
    asset_policy: Mapping[str, Any] = {}
    source_name = ""
    if isinstance(assets, Mapping):
        for candidate in _entry_source_names(name, entry):
            raw = assets.get(candidate)
            if isinstance(raw, Mapping):
                asset_policy = raw
                source_name = candidate
                break

    commands = tuple(
        dict.fromkeys(
            [
                *_as_tuple(asset_policy.get("commands")),
                *_as_tuple(entry.get("requires_commands")),
            ]
        )
    )
    optional = tuple(
        dict.fromkeys(
            [
                *_as_tuple(asset_policy.get("optional_commands")),
                *_as_tuple(entry.get("optional_commands")),
            ]
        )
    )
    python = tuple(
        dict.fromkeys(
            [
                *_as_tuple(asset_policy.get("python_modules")),
                *_as_tuple(entry.get("requires_python")),
            ]
        )
    )
    by_mode: dict[str, tuple[str, ...]] = {}
    for mapping in (
        _commands_by_mode(asset_policy, "commands_by_mode"),
        _commands_by_mode(entry, "requires_commands_by_mode"),
    ):
        for mode, mode_commands in mapping.items():
            by_mode[mode] = tuple(
                dict.fromkeys([*by_mode.get(mode, ()), *mode_commands])
            )

    return CapabilityPolicy(
        required_commands=commands,
        optional_commands=optional,
        required_python=python,
        commands_by_mode=by_mode,
        source=source_name,
    )


def missing_capabilities(
    name: str,
    entry: Mapping[str, Any],
    *,
    mode: str | None = None,
    command_exists: Callable[[str], str | None] | None = None,
    python_exists: Callable[[str], Any] | None = None,
    inventory: Mapping[str, Any] | None = None,
) -> list[str]:
    """Return deterministic missing capability messages for a binary entry."""
    policy = capability_policy_for(name, entry, inventory=inventory)
    which = command_exists or shutil.which
    find_spec = python_exists or importlib.util.find_spec
    required = list(policy.required_commands)
    if mode and mode in policy.commands_by_mode:
        required.extend(policy.commands_by_mode[mode])
    messages: list[str] = []
    for command in tuple(dict.fromkeys(required)):
        if which(command) is None:
            messages.append(f"missing required command: {command}")
    for module in policy.required_python:
        try:
            found = find_spec(module) is not None
        except (ImportError, AttributeError, ValueError):
            found = False
        if not found:
            messages.append(f"missing required python module: {module}")
    return messages


def preflight_binary_capabilities(
    name: str,
    entry: Mapping[str, Any],
    *,
    mode: str | None = None,
    command_exists: Callable[[str], str | None] | None = None,
    python_exists: Callable[[str], Any] | None = None,
) -> None:
    missing = missing_capabilities(
        name,
        entry,
        mode=mode,
        command_exists=command_exists,
        python_exists=python_exists,
    )
    if missing:
        joined = "; ".join(missing)
        raise RuntimeError(f"Capability preflight failed for {name}: {joined}")


def manifest_capability_drift(
    name: str,
    entry: Mapping[str, Any],
    *,
    inventory: Mapping[str, Any] | None = None,
) -> list[str]:
    """Find manifest/inventory disagreements for explicitly duplicated fields."""
    if inventory is None:
        inventory = load_capabilities()
    else:
        validate_capabilities_config(dict(inventory), Path("capability-inventory"))
    assets = inventory.get("assets", {}) if isinstance(inventory, Mapping) else {}
    if not isinstance(assets, Mapping):
        return []
    asset_policy: Mapping[str, Any] | None = None
    source_name = ""
    for candidate in _entry_source_names(name, entry):
        raw = assets.get(candidate)
        if isinstance(raw, Mapping):
            asset_policy = raw
            source_name = candidate
            break
    if asset_policy is None:
        return []
    messages: list[str] = []
    comparisons = (
        ("requires_commands", "commands"),
        ("optional_commands", "optional_commands"),
    )
    for manifest_key, inventory_key in comparisons:
        if manifest_key in entry and inventory_key in asset_policy:
            manifest_values = set(_as_tuple(entry.get(manifest_key)))
            inventory_values = set(_as_tuple(asset_policy.get(inventory_key)))
            if manifest_values != inventory_values:
                messages.append(
                    f"capability drift for {manifest_key}: manifest={sorted(manifest_values)} inventory[{source_name}]={sorted(inventory_values)}"
                )
    return messages
