"""Versioned configuration contracts and non-mutating validation.

The validators used by normal loaders are the authority. The registry describes
and selects those validators; it never coerces inputs or introduces metadata
into existing YAML maps. Version selection is explicit at this API boundary.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Callable

from . import config_validation as rules
from . import paths
from .config_io import load_yaml
from .errors import DotcliError
from .execution_coordinator import inspection_scope
from .read_only_config import load_dotclirc_read_only, load_mapping_read_only
from .services.dotclirc import dotclirc_dir, dotclirc_fragments_exist


@dataclass(frozen=True)
class ConfigurationSchema:
    kind: str
    location: str
    validator: Callable
    root_keys: tuple[str, ...]
    entry_keys: tuple[str, ...] = ()
    root_shape: str = "mapping"
    legacy_formats: tuple[str, ...] = ()
    version_marker: str = "implicit"
    inspectable: bool = True
    version: int = 1

    @property
    def identifier(self) -> str:
        return f"dotcli.config.{self.kind}.v{self.version}"

    def describe(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "schema_id": self.identifier,
            "version": self.version,
            "location": self.location,
            "root_shape": self.root_shape,
            "root_keys": list(self.root_keys),
            "entry_keys": list(self.entry_keys),
            "legacy_formats": list(self.legacy_formats),
            "version_marker": self.version_marker,
            "inspectable": self.inspectable,
        }


def _fields(values) -> tuple[str, ...]:
    return tuple(sorted(values))


_LEGACY = ("json", "json5")
_SCHEMAS = MappingProxyType(
    {
        spec.kind: spec
        for spec in (
            ConfigurationSchema(
                "hosts",
                "bin/hosts.yaml",
                rules.validate_hosts_config,
                (),
                _fields(rules.HOST_ALLOWED_KEYS),
                "host-id map",
                _LEGACY,
            ),
            ConfigurationSchema(
                "dotignore",
                ".dotignore.yaml",
                rules.validate_dotignore_config,
                _fields(rules.DOTIGNORE_ALLOWED_TOP_LEVEL_KEYS),
                _fields(rules.DOTIGNORE_ALLOWED_SECTION_KEYS),
                legacy_formats=_LEGACY,
            ),
            ConfigurationSchema(
                "dotclirc",
                "bin/<config>.yaml or its fragments",
                rules.validate_dotclirc_config,
                _fields(rules.DOTCLIRC_ALLOWED_TOP_LEVEL_KEYS),
                _fields(rules.DOTCLIRC_ALLOWED_FILE_KEYS),
                legacy_formats=_LEGACY,
            ),
            ConfigurationSchema(
                "zsh-plugins",
                "bin/zsh_plugins.yaml",
                rules.validate_zsh_plugins_config,
                _fields(rules.ZSH_TOP_LEVEL_KEYS),
                _fields(rules.ZSH_PLUGIN_ALLOWED_KEYS),
            ),
            ConfigurationSchema(
                "tools",
                "bin/tools.yaml",
                rules.validate_tools_config,
                _fields(rules.TOOLS_TOP_LEVEL_KEYS),
                _fields(rules.TOOLS_ENTRY_KEYS),
            ),
            ConfigurationSchema(
                "binaries",
                "bin/binaries.yaml",
                rules.validate_binaries_config,
                _fields(rules.BINARIES_TOP_LEVEL_KEYS),
                _fields(rules.BINARIES_ENTRY_KEYS),
            ),
            ConfigurationSchema(
                "completions",
                "bin/completions.yaml",
                rules.validate_completions_config,
                _fields(rules.COMPLETIONS_TOP_LEVEL_KEYS),
                _fields(rules.COMPLETIONS_ENTRY_KEYS),
            ),
            ConfigurationSchema(
                "aliases",
                "bin/aliases.yaml",
                rules.validate_aliases_config,
                _fields(rules.ALIASES_TOP_LEVEL_KEYS),
                _fields(rules.ALIASES_ENTRY_KEYS),
            ),
            ConfigurationSchema(
                "env",
                "bin/env.yaml",
                rules.validate_env_config,
                _fields(rules.ENV_TOP_LEVEL_KEYS),
                _fields(rules.ENV_ENTRY_KEYS),
            ),
            ConfigurationSchema(
                "functions",
                "bin/functions.yaml",
                rules.validate_functions_config,
                _fields(rules.FUNCTIONS_TOP_LEVEL_KEYS),
                _fields(rules.FUNCTIONS_ENTRY_KEYS),
            ),
            ConfigurationSchema(
                "warnings",
                "bin/warnings.yaml",
                rules.validate_warnings_config,
                _fields(rules.WARNINGS_TOP_LEVEL_KEYS),
            ),
            ConfigurationSchema(
                "capabilities",
                "bin/script-capabilities.yaml",
                rules.validate_capabilities_config,
                _fields(rules.CAPABILITIES_TOP_LEVEL_KEYS),
                _fields(rules.CAPABILITIES_ENTRY_KEYS),
                version_marker="schema_version (optional for legacy v1)",
            ),
            ConfigurationSchema(
                "env-secrets",
                "bin/env.secrets.yaml.openssl (encrypted payload)",
                rules.validate_env_secrets_config,
                _fields(rules.ENV_SECRETS_TOP_LEVEL_KEYS),
                inspectable=False,
            ),
        )
    }
)
SCHEMA_KINDS = tuple(_SCHEMAS)


def get_schema(kind: str, version: int = 1) -> ConfigurationSchema:
    if kind not in _SCHEMAS:
        raise ValueError("Unknown configuration schema kind")
    spec = _SCHEMAS[kind]
    if type(version) is not int or version != spec.version:
        raise ValueError("Unsupported configuration schema version")
    return spec


def schema_catalog(kind: str | None = None, *, version: int = 1) -> dict[str, Any]:
    kinds = (kind,) if kind is not None else SCHEMA_KINDS
    return {
        "schema": "dotcli.config.catalog.v1",
        "schemas": [get_schema(name, version).describe() for name in kinds],
    }


def validate_document(kind: str, data, path: Path, *, version: int = 1):
    """Apply the same semantic contract as the normal reader/writer."""
    return get_schema(kind, version).validator(data, path)


def _sources(kind: str) -> tuple[Path, list[Path]]:
    if kind == "dotclirc":
        return paths.config_file(), paths.legacy_config_files()
    if kind == "hosts":
        return paths.hosts_file(), paths.legacy_hosts_files()
    if kind == "dotignore":
        return paths.dotignore_file(), paths.legacy_dotignore_files()
    if kind == "capabilities":
        from .capabilities import capabilities_file

        return capabilities_file(), []
    if kind == "zsh-plugins":
        return paths.zsh_plugins_file(), []
    if kind == "env-secrets":
        return paths.env_secrets_file(), []
    return getattr(paths, f"{kind}_file")(), []


def _existing_source(
    kind: str, canonical: Path, legacy: list[Path]
) -> tuple[Path | None, str]:
    if os.path.lexists(canonical) and not canonical.exists():
        return canonical, "yaml"
    if kind == "dotclirc" and dotclirc_fragments_exist(canonical):
        # Let the shared loader refuse ambiguous monolith + fragment state.
        return dotclirc_dir(canonical), "fragments"
    if os.path.lexists(canonical):
        return canonical, "yaml"
    for candidate in legacy:
        if os.path.lexists(candidate):
            return candidate, candidate.suffix.lstrip(".")
    return None, "absent"


def _report_one(spec: ConfigurationSchema) -> dict[str, Any]:
    canonical, legacy = _sources(spec.kind)
    row = {"kind": spec.kind, "schema_id": spec.identifier, "version": spec.version}
    if not spec.inspectable:
        # Never read, decrypt, prompt for, or return encrypted secret material.
        return {
            **row,
            "status": "separate_verification",
            "source_format": "encrypted",
            "detail": "Use dotcli env secrets verify.",
        }
    try:
        source, format_name = _existing_source(spec.kind, canonical, legacy)
        row["source_format"] = format_name
        if source is None:
            return {**row, "status": "not_present"}
        if not source.exists():
            return {
                **row,
                "status": "invalid",
                "detail": "Configuration path is a dangling link.",
            }
        if spec.kind == "dotclirc":
            load_dotclirc_read_only(canonical, legacy)
        elif legacy:
            load_mapping_read_only(canonical, legacy, spec.validator)
        else:
            spec.validator(load_yaml(canonical), canonical)
        return {**row, "status": "valid"}
    except (ValueError, TypeError, OSError, RuntimeError, DotcliError) as exc:
        # Do not return parser source snippets, config keys, or user-authored
        # values to clients. Detailed local loader errors remain available.
        return {
            **row,
            "status": "invalid",
            "error_type": type(exc).__name__,
            "detail": "Configuration cannot be read or does not satisfy the selected schema.",
        }


def inspect_configurations(
    kind: str | None = None, *, version: int = 1
) -> dict[str, Any]:
    """Read only the active runtime's known manifests; never migrate or generate."""
    kinds = (kind,) if kind is not None else SCHEMA_KINDS
    specs = [get_schema(name, version) for name in kinds]
    with inspection_scope():
        rows = [_report_one(spec) for spec in specs]
    invalid = sum(row["status"] == "invalid" for row in rows)
    valid = sum(row["status"] == "valid" for row in rows)
    missing = sum(row["status"] == "not_present" for row in rows)
    separate = sum(row["status"] == "separate_verification" for row in rows)
    return {
        "schema": "dotcli.config.validation.v1",
        "status": "invalid" if invalid else "valid" if valid else "not_verified",
        "valid_count": valid,
        "invalid_count": invalid,
        "not_present_count": missing,
        "separate_verification_count": separate,
        "manifests": rows,
    }
