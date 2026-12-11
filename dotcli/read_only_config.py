"""Read-only configuration loading helpers used by planning operations.

These helpers intentionally never create canonical YAML files or archive legacy
JSON/JSON5 inputs. They allow dry-run code paths to inspect the same logical
configuration without triggering migration side effects.
"""

from __future__ import annotations

from collections.abc import Iterable, MutableMapping
from pathlib import Path
from typing import Any, Callable

from .config_io import load_json, load_json5, load_yaml
from .config_revisions import configuration_exists
from .services.dotclirc import load_dotclirc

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
    if configuration_exists(target):
        data = load_yaml(target)
        validation_path = target
    else:
        data = {}
        validation_path = target
        for candidate in legacy_paths:
            legacy = Path(candidate)
            if not configuration_exists(legacy):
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
    from .execution_coordinator import inspection_scope

    # Use the same normalization/validation path as live loading, with the
    # inspection guard preventing publication and archival of legacy inputs.
    with inspection_scope():
        return dict(load_dotclirc(Path(path), list(legacy_paths)))
