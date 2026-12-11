"""
YAML/JSON configuration helpers.

YAML is used for user-authored configuration that benefits from comments and
round-trip formatting. JSON remains for machine-managed state/tracking files.
"""

from __future__ import annotations

import io
import json
import math
import os
import stat
import threading
from collections.abc import MutableMapping, Sequence
from pathlib import Path
from typing import Any

from .asset_transactions import (
    FilesystemTransaction,
    mark_mutation_conflict,
    transaction_roots,
    verify_mutation_parent,
)
from .config_revisions import (
    ConfigRevision,
    configuration_exists,
    configuration_revision_scope,
    observe_config,
    revision_scope_active,
    verify_revision,
)
from .errors import ManifestValueError
from .filesystem_integrity import PublicationConflict, publish_file

try:
    from ruamel.yaml import YAML, YAMLError
except ImportError:  # pragma: no cover - fallback for reduced test/runtime environments
    import yaml as _pyyaml

    YAMLError = _pyyaml.YAMLError

    class _UniqueSafeLoader(_pyyaml.SafeLoader):
        """Refuse duplicate explicit keys (including ambiguous merged values)."""

    def _unique_yaml_mapping(loader, node):
        loader.flatten_mapping(node)
        result = {}
        for key_node, value_node in node.value:
            key = loader.construct_object(key_node)
            if key in result:
                raise YAMLError("duplicate mapping key")
            result[key] = loader.construct_object(value_node)
        return result

    _UniqueSafeLoader.add_constructor(
        _pyyaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_yaml_mapping
    )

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
            data = _pyyaml.load(stream, Loader=_UniqueSafeLoader)
            if data is None:
                return CommentedMap()
            if isinstance(data, dict):
                return CommentedMap(data)
            return data

        def parse(self, stream):
            return _pyyaml.parse(stream, Loader=_UniqueSafeLoader)

        def dump(self, data, stream) -> None:
            serializable = dict(data) if isinstance(data, dict) else data
            _pyyaml.safe_dump(
                serializable, stream, sort_keys=False, default_flow_style=False
            )


try:
    import json5  # type: ignore
except ImportError:  # pragma: no cover - optional at runtime during migration only
    json5 = None


def _new_yaml() -> YAML:
    parser = YAML()
    parser.preserve_quotes = True
    parser.default_flow_style = False
    parser.allow_duplicate_keys = False
    parser.indent(mapping=2, sequence=4, offset=2)
    return parser


_yaml = _new_yaml()
_yaml_dump_lock = threading.RLock()
MAX_CONFIG_BYTES = 8 * 1024 * 1024
MAX_CONFIG_DEPTH = 64
MAX_CONFIG_NODES = 250_000


MappingLike = MutableMapping[str, Any]


def _ensure_mapping(data: Any, path: Path) -> MappingLike:
    if data is None:
        return {}
    if not isinstance(data, MutableMapping):
        raise ManifestValueError(
            f"Expected a mapping in {path}, got {type(data).__name__}"
        )
    return data


def _read_document(path: Path) -> str:
    if revision_scope_active():
        raw = observe_config(path)
        if raw is None:
            raise FileNotFoundError(path)
        try:
            return raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ManifestValueError(f"Invalid UTF-8 in {path}") from None
    # Opening a FIFO/device as a configuration must not stall CLI/Web.
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ManifestValueError(f"Configuration is not a regular file: {path}")
        with os.fdopen(os.dup(fd), "rb") as handle:
            raw = handle.read(MAX_CONFIG_BYTES + 1)
    finally:
        os.close(fd)
    if len(raw) > MAX_CONFIG_BYTES:
        raise ManifestValueError(f"Configuration exceeds size limit in {path}")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ManifestValueError(f"Invalid UTF-8 in {path}") from None


def validate_document_tree(data: Any, path: Path, *, string_keys: bool = True) -> None:
    """Reject non-data YAML types, recursive/oversized graphs and nonfinite numbers.

    Count expanded nodes, not just identities, so an alias DAG cannot bypass the
    budget. Domain validators additionally require nonempty string keys.
    """
    active: set[int] = set()
    count = 0

    # Only public structural root names are safe to include in diagnostics;
    # user-defined keys (which can themselves contain credentials) are omitted.
    structural_roots = {
        "groups",
        "hosts",
        "common",
        "tools",
        "binaries",
        "completions",
        "aliases",
        "env",
        "functions",
        "secrets",
        "warnings",
        "assets",
        "python_packages",
        "policy",
    }

    def visit(value: Any, depth: int, label: str = "mapping") -> None:
        nonlocal count
        count += 1
        if depth > MAX_CONFIG_DEPTH or count > MAX_CONFIG_NODES:
            raise ManifestValueError(
                f"Configuration nesting or node limit exceeded in {path}"
            )
        if isinstance(value, MutableMapping) or (
            isinstance(value, Sequence)
            and not isinstance(value, (str, bytes, bytearray))
        ):
            identity = id(value)
            if identity in active:
                raise ManifestValueError(f"Recursive configuration in {path}")
            active.add(identity)
            try:
                if isinstance(value, MutableMapping):
                    for key, child in value.items():
                        if string_keys and (
                            not isinstance(key, str) or not key.strip()
                        ):
                            raise ManifestValueError(
                                f"{label} key: Configuration keys must be non-empty strings in {path}"
                            )
                        visit(key, depth + 1)
                        child_label = (
                            key
                            if depth == 0
                            and isinstance(key, str)
                            and key in structural_roots
                            else "mapping"
                        )
                        visit(child, depth + 1, child_label)
                else:
                    for child in value:
                        visit(child, depth + 1)
            finally:
                active.remove(identity)
        elif isinstance(value, float):
            if not math.isfinite(value):
                raise ManifestValueError(f"Nonfinite number in {path}")
        elif value is not None and not isinstance(value, (str, int, bool)):
            raise ManifestValueError(f"Unsupported configuration value type in {path}")

    visit(data, 0)


def _check_yaml_events(text: str, path: Path) -> None:
    # Round-trip YAML can silently replace a recursive alias with null during
    # construction. Inspect anchor dependencies first, before any conversion.
    # Explicit tags and deep nesting also need validation before construction.
    active = set()
    declared = set()
    weights: dict[str, int] = {}
    stack: list[list[Any]] = []
    total = 0

    def account(weight: int) -> None:
        nonlocal total
        total += weight
        if total > MAX_CONFIG_NODES:
            raise ManifestValueError(f"Configuration node limit exceeded in {path}")
        if stack:
            stack[-1][1] += weight

    for index, event in enumerate(_new_yaml().parse(io.StringIO(text))):
        if index > MAX_CONFIG_NODES or len(stack) > MAX_CONFIG_DEPTH:
            raise ManifestValueError(
                f"Configuration nesting or node limit exceeded in {path}"
            )
        kind = type(event).__name__
        anchor = getattr(event, "anchor", None)
        tag = getattr(event, "tag", None)
        if tag is not None and str(tag) not in {
            "tag:yaml.org,2002:str",
            "tag:yaml.org,2002:bool",
            "tag:yaml.org,2002:int",
            "tag:yaml.org,2002:float",
            "tag:yaml.org,2002:null",
            "tag:yaml.org,2002:seq",
            "tag:yaml.org,2002:map",
            "tag:yaml.org,2002:merge",
        }:
            raise ManifestValueError(f"Unsupported YAML tag in {path}")
        if anchor is not None and kind != "AliasEvent":
            if anchor in declared:
                raise ManifestValueError(f"Duplicate YAML anchor in {path}")
            declared.add(anchor)
        if kind in {"MappingStartEvent", "SequenceStartEvent"}:
            if anchor is not None:
                active.add(anchor)
            account(1)
            stack.append([anchor, 1])
        elif kind in {"MappingEndEvent", "SequenceEndEvent"}:
            ended, weight = stack.pop()
            if ended is not None:
                active.discard(ended)
                weights[ended] = weight
            if stack:
                # Its initial collection node was already accounted above.
                stack[-1][1] += weight - 1
        elif kind == "ScalarEvent":
            account(1)
            if anchor is not None:
                weights[anchor] = 1
        elif kind == "AliasEvent":
            if anchor in active:
                raise ManifestValueError(f"Recursive YAML alias in {path}")
            if anchor not in weights:
                raise ManifestValueError(f"Undefined YAML alias in {path}")
            # Bound expanded graph size before the constructor can expand
            # aliases/merges. The post-construction check remains independent.
            account(weights[anchor])


def parse_yaml(text: str, path: Path) -> MappingLike:
    """Parse a bounded round-trip YAML document without leaking source snippets."""
    if len(text.encode("utf-8")) > MAX_CONFIG_BYTES:
        raise ManifestValueError(f"Configuration exceeds size limit in {path}")
    try:
        # Most ordinary manifests have no anchors or explicit tags. A separate
        # event pass is needed when graph or tag syntax may be present.
        if any(marker in text for marker in ("&", "*", "!")):
            _check_yaml_events(text, path)
        data = _new_yaml().load(io.StringIO(text))
    except (YAMLError, RecursionError, TypeError) as exc:
        mark = getattr(exc, "problem_mark", None)
        location = f" at line {mark.line + 1}, column {mark.column + 1}" if mark else ""
        raise ManifestValueError(
            f"Invalid YAML in {path}{location} ({type(exc).__name__})"
        ) from None
    data = _ensure_mapping(data, path)
    validate_document_tree(data, path, string_keys=False)
    return data


def load_yaml(path: Path) -> MappingLike:
    """Load YAML with strict parse rules, preserving ruamel round-trip objects."""
    if not (
        configuration_exists(path) if revision_scope_active() else os.path.lexists(path)
    ):
        return {}
    return parse_yaml(_read_document(path), path)


def _write_text_and_sync(handle: Any, text: str) -> None:
    handle.write(text)
    handle.flush()
    os.fsync(handle.fileno())


def text_matches(path: Path, text: str, *, mode: int | None = None) -> bool:
    """Compare bounded regular-file bytes without following a destination link."""
    from .deployment_plan import _observe

    observed = _observe(Path(os.path.abspath(path)), "content")
    return (
        observed.kind == "file"
        and observed.stamp[1][5] == 1
        and observed.content == text.encode("utf-8")
        and (mode is None or observed.mode == mode)
    )


def atomic_write_text(
    path: Path,
    text: str,
    *,
    mode: int | None = None,
    create_only: bool = False,
    new_mode: int | None = None,
    add_execute: bool = False,
) -> None:
    """Publish a complete text candidate without following a destination link."""

    def write(fd: int) -> None:
        with os.fdopen(os.dup(fd), "w", encoding="utf-8", newline="") as handle:
            _write_text_and_sync(handle, text)

    try:
        publish_file(
            Path(path),
            write,
            mode=mode,
            witness=verify_mutation_parent(path),
            create_only=create_only,
            new_mode=new_mode,
            add_execute=add_execute,
        )
    except PublicationConflict as exc:
        mark_mutation_conflict(exc.path)
        raise


def dump_yaml(
    path: Path, data: MappingLike, *, expected_revision: ConfigRevision | None = None
) -> None:
    """Serialize YAML fully, then atomically replace the live file."""
    stream = io.StringIO()
    with _yaml_dump_lock:
        _yaml.dump(data, stream)
    _publish_config_text(path, stream.getvalue(), expected_revision)


def _publish_config_text(
    path: Path, text: str, expected_revision: ConfigRevision | None
) -> None:
    if expected_revision is None:
        atomic_write_text(path, text)
    else:
        from .asset_transactions import mutation_scope
        from .config_revisions import observe_revision

        if Path(os.path.abspath(path)) != expected_revision.path:
            raise ValueError("Configuration revision belongs to a different path")
        with configuration_revision_scope():
            observe_revision(expected_revision)
            with mutation_scope([path]):
                verify_revision(expected_revision)
                atomic_write_text(path, text)


def dump_json(
    path: Path,
    data: MappingLike,
    *,
    indent: int = 2,
    expected_revision: ConfigRevision | None = None,
) -> None:
    """Serialize JSON fully, then atomically replace the live file."""
    text = json.dumps(data, indent=indent)
    if not text.endswith("\n"):
        text += "\n"
    _publish_config_text(path, text, expected_revision)


def dump_yaml_to_stream(data: MappingLike, stream: Any) -> None:
    """Write a YAML mapping to an open stream."""
    with _yaml_dump_lock:
        _yaml.dump(data, stream)


def _unique_json(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ManifestValueError("Duplicate JSON mapping key")
        result[key] = value
    return result


def _nonfinite_json(_value):
    raise ManifestValueError("Nonfinite JSON number")


def load_json(path: Path) -> dict[str, Any]:
    """Load an unambiguous JSON mapping from disk."""
    if not (
        configuration_exists(path) if revision_scope_active() else os.path.lexists(path)
    ):
        return {}
    try:
        data = json.loads(
            _read_document(path),
            object_pairs_hook=_unique_json,
            parse_constant=_nonfinite_json,
        )
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ManifestValueError(
            f"Invalid JSON in {path} ({type(exc).__name__})"
        ) from None
    if data is None:
        raise ManifestValueError(f"Expected a mapping in {path}")
    result = dict(_ensure_mapping(data, path))
    validate_document_tree(result, path)
    return result


def load_json5(path: Path) -> dict[str, Any]:
    """Load an unambiguous legacy JSON5 mapping from disk."""
    if not (
        configuration_exists(path) if revision_scope_active() else os.path.lexists(path)
    ):
        return {}
    if json5 is None:
        raise RuntimeError(
            "json5 is required to migrate legacy .json5 configuration files"
        )
    try:
        data = json5.loads(
            _read_document(path),
            allow_duplicate_keys=False,
            parse_constant=_nonfinite_json,
        )
    except (ValueError, RecursionError) as exc:
        raise ManifestValueError(
            f"Invalid JSON5 in {path} ({type(exc).__name__})"
        ) from None
    if data is None:
        raise ManifestValueError(f"Expected a mapping in {path}")
    result = dict(_ensure_mapping(data, path))
    validate_document_tree(result, path)
    return result


def _backup_legacy_file(
    path: Path, *, transaction: FilesystemTransaction | None = None
) -> Path:
    backup_path = path.with_name(f"{path.name}.migrated.bak")
    counter = 1
    while backup_path.exists() or backup_path.is_symlink():
        backup_path = path.with_name(f"{path.name}.migrated.{counter}.bak")
        counter += 1
    if transaction is None:
        with FilesystemTransaction([path]) as owned:
            owned.move_aside(path, backup_path)
            owned.commit()
    else:
        transaction.move_aside(path, backup_path)
    return backup_path


@configuration_revision_scope()
def migrate_legacy_config(
    yaml_path: Path, legacy_paths: list[Path], validator: Any | None = None
) -> MappingLike:
    """Migrate the first existing legacy JSON/JSON5 config to YAML atomically."""
    if configuration_exists(yaml_path):
        current = load_yaml(yaml_path)
        if validator is not None:
            validator(current, yaml_path)
        return current
    for legacy_path in legacy_paths:
        if not configuration_exists(legacy_path):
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
    if configuration_exists(yaml_path):
        data = load_yaml(yaml_path)
        if validator is not None:
            validator(data, yaml_path)
        return data
    from .execution_coordinator import is_inspection

    if is_inspection():
        from .read_only_config import load_mapping_read_only

        return load_mapping_read_only(yaml_path, legacy_paths, validator)
    with configuration_revision_scope():
        if configuration_exists(yaml_path):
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


def edit_yaml_config(path: Path, editor, validator) -> bool:
    """Edit a private copy and publish only a validated, unchanged-base revision.

    An external editor never receives the live manifest path. Its exit status
    and the candidate's schema must succeed before native publication.
    """
    import tempfile

    from .config_revisions import observe_revision, read_revision

    with configuration_revision_scope():
        revision, raw = read_revision(path)
        observe_revision(revision)
        with tempfile.TemporaryDirectory(prefix="dotcli-config-edit-") as directory:
            candidate = Path(directory) / Path(path).name
            with candidate.open("xb") as handle:
                os.fchmod(handle.fileno(), 0o600)
                handle.write(raw if raw is not None else b"{}\n")
            editor(candidate)
            _, updated = read_revision(candidate)
            if updated is None:
                raise ManifestValueError("Configuration editor removed its candidate")
            try:
                text = updated.decode("utf-8-sig")
            except UnicodeDecodeError:
                raise ManifestValueError(
                    "Configuration editor returned invalid UTF-8"
                ) from None
            validator(parse_yaml(text, path), path)
            if updated == raw:
                verify_revision(revision)
                return False
            # Preserve editor text (including comments) rather than reserialize.
            _publish_config_text(path, updated.decode("utf-8"), revision)
            return True
