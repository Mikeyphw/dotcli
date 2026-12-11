"""Dotclirc fragment IO service.

Pure, reusable config loading/writing logic shared by CLI and future TUI.
"""

from __future__ import annotations

from collections.abc import Iterable, MutableMapping
from pathlib import Path
from typing import Any

from dotcli.asset_transactions import FilesystemTransaction, transaction_unlink
from dotcli.config_io import (
    _backup_legacy_file,
    dump_yaml,
    load_json,
    load_json5,
    load_yaml,
)
from dotcli.config_revisions import (
    configuration_exists,
    configuration_fragments,
    configuration_revision_scope,
)
from dotcli.config_validation import format_config_error, validate_dotclirc_config
from dotcli.errors import NotFoundError, ValidationError
from dotcli.invariants import validate_host_id
from dotcli.paths import config_file, legacy_config_files

MappingLike = MutableMapping[str, Any]
HOST_METADATA_KEYS = {
    "enabled",
    "ssh_host",
    "chroot_path",
    "kind",
    "wake_method",
    "wake_port",
    "ip",
    "port",
    "user",
    "home",
}


def dotclirc_dir(path: Path | None = None) -> Path:
    """Return the fragment directory for a dotclirc YAML path."""
    return (path or config_file()).with_suffix("")


def dotclirc_common_file(path: Path | None = None) -> Path:
    return dotclirc_dir(path) / "common.yaml"


def dotclirc_hosts_dir(path: Path | None = None) -> Path:
    return dotclirc_dir(path) / "hosts"


def dotclirc_host_file(host: str, path: Path | None = None) -> Path:
    try:
        safe_host = validate_host_id(host, "Dotclirc host fragment")
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    return dotclirc_hosts_dir(path) / f"{safe_host}.yaml"


def dotclirc_fragments_exist(path: Path | None = None) -> bool:
    common_path = dotclirc_common_file(path)
    hosts_path = dotclirc_hosts_dir(path)
    common_exists = configuration_exists(common_path)
    fragments = configuration_fragments(hosts_path)
    return common_exists or bool(fragments)


def _legacy_paths(paths: Iterable[Path] | None) -> list[Path]:
    return list(paths) if paths is not None else legacy_config_files()


def _validation_error(exc: Exception, path: Path) -> ValidationError:
    return ValidationError(format_config_error(exc, path))


def _load_fragment(path: Path) -> MappingLike:
    try:
        return load_yaml(path)
    except FileNotFoundError as exc:
        raise NotFoundError(str(path)) from exc
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        raise _validation_error(exc, path) from exc


def _validate(config: MappingLike, path: Path) -> None:
    try:
        validate_dotclirc_config(config, path)
    except (TypeError, ValueError) as exc:
        raise _validation_error(exc, path) from exc


def _normalize_legacy_shape(data: MappingLike) -> dict[str, Any]:
    """Convert flat legacy host mappings into metadata + files blocks."""
    if set(data) - {"common", "hosts"}:
        raise ValueError("Unknown Dotclirc top-level keys")
    common = data.get("common")
    if common is None:
        common = {}
    hosts = data.get("hosts")
    if hosts is None:
        hosts = {}
    normalized_hosts: dict[str, Any] = {}
    if isinstance(hosts, MutableMapping):
        for host_name, host_value in hosts.items():
            if not isinstance(host_value, MutableMapping):
                normalized_hosts[host_name] = host_value
                continue
            if "files" in host_value:
                normalized_hosts[host_name] = dict(host_value)
                continue
            metadata = {
                key: value
                for key, value in host_value.items()
                if key in HOST_METADATA_KEYS
            }
            files = {
                key: value
                for key, value in host_value.items()
                if key not in HOST_METADATA_KEYS
            }
            normalized_hosts[host_name] = {**metadata, "files": files}
    else:
        normalized_hosts = hosts  # validation below reports the shape error
    return {"common": common, "hosts": normalized_hosts}


def _load_monolith(path: Path) -> dict[str, Any]:
    try:
        data = _normalize_legacy_shape(load_yaml(path))
        _validate(data, path)
        return data
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        if isinstance(exc, ValidationError):
            raise
        raise _validation_error(exc, path) from exc


def _migrate_legacy_dotclirc(
    config_path: Path, legacy_paths: Iterable[Path]
) -> dict[str, Any]:
    for candidate in legacy_paths:
        legacy = Path(candidate)
        if not configuration_exists(legacy):
            continue
        try:
            raw = load_json5(legacy) if legacy.suffix == ".json5" else load_json(legacy)
            data = _normalize_legacy_shape(raw)
            # Validation happens before either canonical publication or archival.
            _validate(data, legacy)
            from dotcli.execution_coordinator import is_inspection

            if is_inspection():
                return data
            with FilesystemTransaction([config_path, legacy]) as transaction:
                dump_yaml(config_path, data)
                _backup_legacy_file(legacy, transaction=transaction)
                transaction.commit()
            return data
        except ValidationError:
            raise
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            raise _validation_error(exc, legacy) from exc
    empty = {"common": {}, "hosts": {}}
    _validate(empty, config_path)
    return empty


def _load_fragments(config_path: Path) -> dict[str, Any]:
    merged: dict[str, Any] = {"common": {}, "hosts": {}}
    common_path = dotclirc_common_file(config_path)
    if configuration_exists(common_path):
        common_data = _load_fragment(common_path)
        _validate({"common": common_data, "hosts": {}}, common_path)
        merged["common"] = common_data

    hosts_path = dotclirc_hosts_dir(config_path)
    if hosts_path.exists():
        for host_path in configuration_fragments(hosts_path):
            host_name = host_path.stem
            host_data = _load_fragment(host_path)
            normalized = _normalize_legacy_shape(
                {"common": {}, "hosts": {host_name: host_data}}
            )
            _validate(normalized, host_path)
            merged["hosts"][host_name] = normalized["hosts"][host_name]

    _validate(merged, dotclirc_dir(config_path))
    return merged


def _mixed_state(config_path: Path) -> bool:
    return configuration_exists(config_path) and dotclirc_fragments_exist(config_path)


def load_dotclirc(
    path: Path | None = None, legacy_paths: Iterable[Path] | None = None
) -> dict[str, Any]:
    """Load Dotclirc while rejecting ambiguous monolith+fragment states."""
    config_path = Path(path or config_file())
    if _mixed_state(config_path):
        raise ValidationError(
            "Ambiguous Dotclirc state: both the monolithic config and split "
            f"fragments exist for {config_path}. Run `dotcli config split-dotclirc --force` "
            "to reconcile the state explicitly."
        )

    if dotclirc_fragments_exist(config_path):
        return _load_fragments(config_path)

    if configuration_exists(config_path):
        return _load_monolith(config_path)
    with configuration_revision_scope():
        if _mixed_state(config_path):
            raise ValidationError("Ambiguous Dotclirc state; reload and retry.")
        if dotclirc_fragments_exist(config_path):
            return _load_fragments(config_path)
        if configuration_exists(config_path):
            return _load_monolith(config_path)
        return _migrate_legacy_dotclirc(config_path, _legacy_paths(legacy_paths))


def fragment_mutation_paths(config: MappingLike, config_path: Path) -> list[Path]:
    """Exact authorities affected by a complete split write."""
    _validate(config, dotclirc_dir(config_path))
    desired = [
        dotclirc_host_file(name, config_path)
        for name in (config.get("hosts", {}) or {})
    ]
    existing = configuration_fragments(dotclirc_hosts_dir(config_path))
    return [config_path, dotclirc_common_file(config_path), *desired, *existing]


def single_fragment_mutation_paths(
    config: MappingLike, config_path: Path, target: Path
) -> list[Path]:
    if not dotclirc_fragments_exist(config_path) and configuration_exists(config_path):
        return fragment_mutation_paths(config, config_path)
    return [target]


def _write_all_fragments(
    config: MappingLike, config_path: Path, *, mutation_paths: list[Path]
) -> list[Path]:
    _validate(config, dotclirc_dir(config_path))
    common_target = dotclirc_common_file(config_path)
    hosts_dir = dotclirc_hosts_dir(config_path)
    desired_hosts = {str(name) for name in (config.get("hosts", {}) or {})}

    dump_yaml(common_target, config.get("common", {}) or {})
    written = [common_target]
    for host_name in sorted(desired_hosts):
        target = dotclirc_host_file(host_name, config_path)
        dump_yaml(
            target,
            (config.get("hosts", {}) or {}).get(host_name, {}) or {"files": {}},
        )
        written.append(target)

    for stale in sorted(set(mutation_paths)):
        if (
            stale.parent == hosts_dir
            and stale.suffix == ".yaml"
            and stale.stem not in desired_hosts
        ):
            transaction_unlink(stale, missing_ok=True)
    return written


def save_dotclirc(config: MappingLike, path: Path | None = None) -> list[Path]:
    """Write a complete split Dotclirc transaction and remove stale authority."""
    config_path = Path(path or config_file())
    mutation_paths = fragment_mutation_paths(config, config_path)
    with FilesystemTransaction(
        mutation_paths, directories=[dotclirc_hosts_dir(config_path)]
    ) as transaction:
        written = _write_all_fragments(
            config, config_path, mutation_paths=mutation_paths
        )
        transaction_unlink(config_path, missing_ok=True)
        configuration_fragments(dotclirc_hosts_dir(config_path))
        transaction.commit()
    return written


def save_dotclirc_fragment(
    config: MappingLike,
    scope: str,
    host: str | None = None,
    path: Path | None = None,
) -> Path:
    """Write common.yaml or one host fragment without leaving mixed authority."""
    config_path = Path(path or config_file())
    _validate(config, dotclirc_dir(config_path))

    if scope == "common":
        target = dotclirc_common_file(config_path)
        data = config.get("common", {}) or {}
    elif scope == "host":
        if not host:
            raise ValidationError(
                "host is required when saving a host dotclirc fragment"
            )
        target = dotclirc_host_file(host, config_path)
        hosts = config.get("hosts", {}) or {}
        data = hosts.get(host, {}) or {"files": {}}
    else:
        raise ValidationError("scope must be 'common' or 'host'")

    migration = not dotclirc_fragments_exist(config_path) and configuration_exists(
        config_path
    )
    mutation_paths = (
        fragment_mutation_paths(config, config_path) if migration else [target]
    )
    with FilesystemTransaction(
        mutation_paths,
        directories=[dotclirc_hosts_dir(config_path)] if migration else [],
    ) as transaction:
        if migration:
            _write_all_fragments(config, config_path, mutation_paths=mutation_paths)
            transaction_unlink(config_path, missing_ok=True)
        else:
            dump_yaml(target, data)
        configuration_fragments(dotclirc_hosts_dir(config_path))
        transaction.commit()
    return target


@configuration_revision_scope()
def split_dotclirc(
    path: Path | None = None,
    legacy_paths: Iterable[Path] | None = None,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """Split/reconcile Dotclirc with explicit force handling for mixed state."""
    config_path = Path(path or config_file())
    fragments_exist = dotclirc_fragments_exist(config_path)
    mixed = configuration_exists(config_path) and fragments_exist

    if mixed and not force:
        raise ValidationError(
            "Both monolithic Dotclirc and split fragments exist; use --force "
            "to make the monolithic file authoritative and reconcile fragments."
        )

    if mixed and force:
        config = _load_monolith(config_path)
    elif fragments_exist:
        config = _load_fragments(config_path)
        if not force:
            return {
                "config": config,
                "written": [
                    dotclirc_common_file(config_path),
                    *sorted(dotclirc_hosts_dir(config_path).glob("*.yaml")),
                ],
                "host_count": len((config.get("hosts", {}) or {}).keys()),
                "fragments_dir": dotclirc_dir(config_path),
                "legacy_path": config_path,
                "changed": False,
            }
    else:
        config = load_dotclirc(config_path, legacy_paths)

    written = save_dotclirc(config, config_path)
    return {
        "config": config,
        "written": written,
        "host_count": len((config.get("hosts", {}) or {}).keys()),
        "fragments_dir": dotclirc_dir(config_path),
        "legacy_path": config_path,
        "changed": True,
    }
