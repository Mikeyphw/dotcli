"""Read-only configuration loading helpers used by planning operations.

These helpers intentionally never create canonical YAML files or archive legacy
JSON/JSON5 inputs. They allow dry-run code paths to inspect the same logical
configuration without triggering migration side effects.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Iterable, MutableMapping

from .config_io import load_json, load_json5, load_yaml
from .config_validation import validate_dotclirc_config
from .services.dotclirc import dotclirc_dir, dotclirc_fragments_exist, load_dotclirc

MappingLike = MutableMapping[str, Any]
Validator = Callable[[MappingLike, Path], Any]


def _load_legacy_mapping(path: Path) -> MappingLike:
    if path.suffix == ".json5":
        return load_json5(path)
    return load_json(path)


def load_mapping_read_only(
    yaml_path: Path,
    legacy_paths: Iterable[Path],
    validator: Validator | None = None,
) -> MappingLike:
    """Load canonical or legacy config without migrating either representation."""
    target = Path(yaml_path)
    if target.exists():
        data = load_yaml(target)
        validation_path = target
    else:
        data = {}
        validation_path = target
        for candidate in legacy_paths:
            legacy = Path(candidate)
            if not legacy.exists():
                continue
            data = _load_legacy_mapping(legacy)
            validation_path = legacy
            break

    if validator is not None:
        validator(data, validation_path)
    return data


def load_dotclirc_read_only(
    path: Path,
    legacy_paths: Iterable[Path],
) -> dict[str, Any]:
    """Load Dotclirc without converting a legacy monolithic file to YAML."""
    config_path = Path(path)
    if config_path.exists() or dotclirc_fragments_exist(config_path):
        # With either canonical representation already present, load_dotclirc
        # performs no legacy migration. Pass an empty legacy list as a second
        # guard against an accidental migration if its implementation changes.
        data = load_dotclirc(config_path, [])
        return dict(data)

    for candidate in legacy_paths:
        legacy = Path(candidate)
        if not legacy.exists():
            continue
        data = dict(_load_legacy_mapping(legacy))
        validate_dotclirc_config(data, legacy)
        return data

    empty: dict[str, Any] = {"common": {}, "hosts": {}}
    validate_dotclirc_config(empty, dotclirc_dir(config_path))
    return empty
