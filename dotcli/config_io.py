"""
YAML/JSON configuration helpers.

YAML is used for user-authored configuration that benefits from comments and
round-trip formatting. JSON remains for machine-managed state/tracking files.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, MutableMapping

from ruamel.yaml import YAML

try:
    import json5  # type: ignore
except ImportError:  # pragma: no cover - optional at runtime during migration only
    json5 = None


_yaml = YAML()
_yaml.preserve_quotes = True
_yaml.default_flow_style = False
_yaml.indent(mapping=2, sequence=4, offset=2)

MappingLike = MutableMapping[str, Any]


def _ensure_mapping(data: Any, path: Path) -> MappingLike:
    if data is None:
        return {}
    if not isinstance(data, MutableMapping):
        raise TypeError(f"Expected a mapping in {path}, got {type(data).__name__}")
    return data


def load_yaml(path: Path) -> MappingLike:
    """Load a YAML mapping from disk, preserving ruamel round-trip objects."""
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as handle:
        data = _yaml.load(handle)
    return _ensure_mapping(data, path)


def dump_yaml(path: Path, data: MappingLike) -> None:
    """Write a YAML mapping to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        _yaml.dump(data, handle)


def dump_yaml_to_stream(data: MappingLike, stream: Any) -> None:
    """Write a YAML mapping to an open stream."""
    _yaml.dump(data, stream)


def load_json(path: Path) -> dict[str, Any]:
    """Load a JSON mapping from disk."""
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    return dict(_ensure_mapping(data, path))


def load_json5(path: Path) -> dict[str, Any]:
    """Load a JSON5 mapping from disk."""
    if not path.exists():
        return {}
    if json5 is None:
        raise RuntimeError("json5 is required to migrate legacy .json5 configuration files")
    with path.open("r", encoding="utf-8") as handle:
        data = json5.load(handle)
    return dict(_ensure_mapping(data, path))


def _backup_legacy_file(path: Path) -> Path:
    backup_path = path.with_name(f"{path.name}.migrated.bak")
    counter = 1
    while backup_path.exists():
        backup_path = path.with_name(f"{path.name}.migrated.{counter}.bak")
        counter += 1
    shutil.move(str(path), str(backup_path))
    return backup_path


def migrate_legacy_config(yaml_path: Path, legacy_paths: list[Path]) -> MappingLike:
    """Migrate the first existing legacy JSON/JSON5 config to YAML."""
    for legacy_path in legacy_paths:
        if not legacy_path.exists():
            continue
        if legacy_path.suffix == ".json5":
            data = load_json5(legacy_path)
        else:
            data = load_json(legacy_path)
        dump_yaml(yaml_path, data)
        _backup_legacy_file(legacy_path)
        return load_yaml(yaml_path)
    return {}


def load_yaml_with_legacy_migration(yaml_path: Path, legacy_paths: list[Path]) -> MappingLike:
    """Load YAML, automatically migrating legacy JSON/JSON5 files if needed."""
    if yaml_path.exists():
        return load_yaml(yaml_path)
    return migrate_legacy_config(yaml_path, legacy_paths)


def load_validated_yaml_with_legacy_migration(
    yaml_path: Path,
    legacy_paths: list[Path],
    validator: Any | None = None,
) -> MappingLike:
    """Load YAML with legacy migration and optional schema validation."""
    data = load_yaml_with_legacy_migration(yaml_path, legacy_paths)
    if validator is not None:
        validator(data, yaml_path)
    return data
