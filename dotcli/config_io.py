"""
YAML/JSON configuration helpers.

YAML is used for user-authored configuration that benefits from comments and
round-trip formatting. JSON remains for machine-managed state/tracking files.
"""

from __future__ import annotations

import io
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any, MutableMapping

from .asset_transactions import FilesystemTransaction, transaction_roots

try:
    from ruamel.yaml import YAML, YAMLError
except ImportError:  # pragma: no cover - fallback for reduced test/runtime environments
    import yaml as _pyyaml

    YAMLError = _pyyaml.YAMLError

    class CommentedMap(dict):
        """Minimal stand-in for ruamel.yaml.comments.CommentedMap."""

    class YAML:  # type: ignore[override]
        """Minimal fallback with a subset of the ruamel YAML API."""

        def __init__(self) -> None:
            self.preserve_quotes = True
            self.default_flow_style = False

        def indent(self, mapping: int = 2, sequence: int = 4, offset: int = 2) -> None:
            return None

        def load(self, stream):
            data = _pyyaml.safe_load(stream)
            if data is None:
                return CommentedMap()
            if isinstance(data, dict):
                return CommentedMap(data)
            return data

        def dump(self, data, stream) -> None:
            serializable = dict(data) if isinstance(data, dict) else data
            _pyyaml.safe_dump(
                serializable, stream, sort_keys=False, default_flow_style=False
            )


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
        raise ValueError(f"Expected a mapping in {path}, got {type(data).__name__}")
    return data


def load_yaml(path: Path) -> MappingLike:
    """Load a YAML mapping from disk, preserving ruamel round-trip objects."""
    if not path.exists():
        return {}
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = _yaml.load(handle)
    except YAMLError as exc:
        raise ValueError(f"Invalid YAML in {path}: {exc}") from exc
    return _ensure_mapping(data, path)


def _write_text_and_sync(handle: Any, text: str) -> None:
    handle.write(text)
    handle.flush()
    os.fsync(handle.fileno())


def _fsync_directory(path: Path) -> None:
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    try:
        fd = os.open(path, flags)
    except OSError:
        return
    try:
        try:
            os.fsync(fd)
        except OSError:
            # The file itself is already fsync'd. Directory fsync is best-effort
            # on filesystems/platforms that do not support it.
            pass
    finally:
        os.close(fd)


def atomic_write_text(path: Path, text: str, *, mode: int | None = None) -> None:
    """Atomically publish text using a unique same-directory temporary file."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    previous_mode: int | None = None
    try:
        previous_mode = destination.stat().st_mode & 0o7777
    except OSError:
        pass

    fd, temp_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".tmp", dir=str(destination.parent)
    )
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            _write_text_and_sync(handle, text)
        if mode is not None:
            os.chmod(temp_path, mode)
        elif previous_mode is not None:
            os.chmod(temp_path, previous_mode)
        os.replace(temp_path, destination)
        _fsync_directory(destination.parent)
    except BaseException:
        try:
            temp_path.unlink()
        except FileNotFoundError:
            pass
        raise


def dump_yaml(path: Path, data: MappingLike) -> None:
    """Serialize YAML fully, then atomically replace the live file."""
    stream = io.StringIO()
    _yaml.dump(data, stream)
    atomic_write_text(path, stream.getvalue())


def dump_json(path: Path, data: MappingLike, *, indent: int = 2) -> None:
    """Serialize JSON fully, then atomically replace the live file."""
    text = json.dumps(data, indent=indent)
    if not text.endswith("\n"):
        text += "\n"
    atomic_write_text(path, text)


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
        raise RuntimeError(
            "json5 is required to migrate legacy .json5 configuration files"
        )
    with path.open("r", encoding="utf-8") as handle:
        data = json5.load(handle)
    return dict(_ensure_mapping(data, path))


def _backup_legacy_file(path: Path, *, transaction: FilesystemTransaction | None = None) -> Path:
    backup_path = path.with_name(f"{path.name}.migrated.bak")
    counter = 1
    while backup_path.exists() or backup_path.is_symlink():
        backup_path = path.with_name(f"{path.name}.migrated.{counter}.bak")
        counter += 1
    if transaction is None:
        shutil.move(str(path), str(backup_path))
    else:
        transaction.move_aside(path, backup_path)
    return backup_path


def migrate_legacy_config(
    yaml_path: Path, legacy_paths: list[Path], validator: Any | None = None
) -> MappingLike:
    """Migrate the first existing legacy JSON/JSON5 config to YAML atomically."""
    for legacy_path in legacy_paths:
        if not legacy_path.exists():
            continue
        if legacy_path.suffix == ".json5":
            data = load_json5(legacy_path)
        else:
            data = load_json(legacy_path)
        if validator is not None:
            validator(data, legacy_path)
        # Capture only the two authorities; the transaction records the exact
        # sibling backup rename and restores it without touching other files.
        with FilesystemTransaction(
            transaction_roots([yaml_path, legacy_path])
        ) as transaction:
            dump_yaml(yaml_path, data)
            _backup_legacy_file(legacy_path, transaction=transaction)
            transaction.commit()
        return load_yaml(yaml_path)
    return {}


def load_yaml_with_legacy_migration(
    yaml_path: Path, legacy_paths: list[Path], validator: Any | None = None
) -> MappingLike:
    """Load YAML, automatically migrating legacy JSON/JSON5 files if needed."""
    if yaml_path.exists():
        data = load_yaml(yaml_path)
        if validator is not None:
            validator(data, yaml_path)
        return data
    return migrate_legacy_config(yaml_path, legacy_paths, validator)


def load_validated_yaml_with_legacy_migration(
    yaml_path: Path,
    legacy_paths: list[Path],
    validator: Any | None = None,
) -> MappingLike:
    """Load YAML with legacy migration and optional schema validation."""
    return load_yaml_with_legacy_migration(yaml_path, legacy_paths, validator)
