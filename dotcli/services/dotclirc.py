"""Dotclirc fragment IO service.

Pure, reusable config loading/writing logic shared by CLI and future TUI.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, MutableMapping

from dotcli.config_io import dump_yaml, load_json, load_json5, load_yaml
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
    return common_path.exists() or (
        hosts_path.exists() and any(hosts_path.glob("*.yaml"))
    )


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
                normalized_hosts[str(host_name)] = host_value
                continue
            if "files" in host_value:
                normalized_hosts[str(host_name)] = dict(host_value)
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
            normalized_hosts[str(host_name)] = {**metadata, "files": files}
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


def _backup_legacy(path: Path) -> Path:
    backup = path.with_name(f"{path.name}.migrated.bak")
    index = 1
    while backup.exists():
        backup = path.with_name(f"{path.name}.migrated.{index}.bak")
        index += 1
    shutil.move(str(path), str(backup))
    return backup


def _migrate_legacy_dotclirc(
    config_path: Path, legacy_paths: Iterable[Path]
) -> dict[str, Any]:
    for candidate in legacy_paths:
        legacy = Path(candidate)
        if not legacy.exists():
            continue
        try:
            raw = load_json5(legacy) if legacy.suffix == ".json5" else load_json(legacy)
            data = _normalize_legacy_shape(raw)
            # Validation happens before either canonical publication or archival.
            _validate(data, legacy)
            dump_yaml(config_path, data)
            try:
                _backup_legacy(legacy)
            except OSError:
                # Canonical data is durable; preserve the legacy source if its
                # archival rename cannot be completed.
                pass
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
    if common_path.exists():
        common_data = _load_fragment(common_path)
        _validate({"common": common_data, "hosts": {}}, common_path)
        merged["common"] = common_data

    hosts_path = dotclirc_hosts_dir(config_path)
    if hosts_path.exists():
        for host_path in sorted(hosts_path.glob("*.yaml")):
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
    return config_path.exists() and dotclirc_fragments_exist(config_path)


def load_dotclirc(
    path: Path | None = None, legacy_paths: Iterable[Path] | None = None
) -> dict[str, Any]:
    """Load Dotclirc while rejecting ambiguous monolith+fragment states."""
    config_path = Path(path or config_file())
    if _mixed_state(config_path):
        raise ValidationError(
            "Ambiguous Dotclirc state: both the monolithic config and split "
            f"fragments exist for {config_path}. Run `dotcli config split --force` "
            "to reconcile the state explicitly."
        )

    if dotclirc_fragments_exist(config_path):
        return _load_fragments(config_path)

    if config_path.exists():
        return _load_monolith(config_path)
    return _migrate_legacy_dotclirc(config_path, _legacy_paths(legacy_paths))


@dataclass
class _Snapshot:
    path: Path
    existed: bool
    was_dir: bool
    backup: Path | None


class _Transaction:
    """Rollback the monolith and fragment tree as one logical write."""

    def __init__(self, config_path: Path) -> None:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        self._temp = Path(
            tempfile.mkdtemp(prefix=".dotclirc-transaction-", dir=config_path.parent)
        )
        self._snapshots: list[_Snapshot] = []
        self.capture(config_path)
        self.capture(dotclirc_dir(config_path))

    def capture(self, path: Path) -> None:
        target = Path(path)
        existed = target.exists() or target.is_symlink()
        was_dir = target.is_dir() and not target.is_symlink()
        backup: Path | None = None
        if existed:
            backup = self._temp / f"snapshot-{len(self._snapshots)}"
            if was_dir:
                shutil.copytree(
                    target,
                    backup,
                    symlinks=True,
                    copy_function=shutil.copy2,
                )
            elif target.is_symlink():
                backup.symlink_to(os.readlink(target))
            else:
                shutil.copy2(target, backup)
        self._snapshots.append(_Snapshot(target, existed, was_dir, backup))

    @staticmethod
    def _remove(path: Path) -> None:
        if path.is_symlink() or path.is_file():
            path.unlink(missing_ok=True)
        elif path.is_dir():
            shutil.rmtree(path)

    def rollback(self) -> None:
        for snap in reversed(self._snapshots):
            self._remove(snap.path)
            if not snap.existed or snap.backup is None:
                continue
            snap.path.parent.mkdir(parents=True, exist_ok=True)
            if snap.was_dir:
                shutil.copytree(
                    snap.backup,
                    snap.path,
                    symlinks=True,
                    copy_function=shutil.copy2,
                )
            elif snap.backup.is_symlink():
                snap.path.symlink_to(os.readlink(snap.backup))
            else:
                shutil.copy2(snap.backup, snap.path)

    def close(self) -> None:
        shutil.rmtree(self._temp, ignore_errors=True)


def _write_all_fragments(config: MappingLike, config_path: Path) -> list[Path]:
    _validate(config, dotclirc_dir(config_path))
    common_target = dotclirc_common_file(config_path)
    hosts_dir = dotclirc_hosts_dir(config_path)
    desired_hosts = {
        str(name)
        for name in ((config.get("hosts", {}) or {}).keys())
    }

    dump_yaml(common_target, config.get("common", {}) or {})
    written = [common_target]
    for host_name in sorted(desired_hosts):
        target = dotclirc_host_file(host_name, config_path)
        dump_yaml(
            target,
            (config.get("hosts", {}) or {}).get(host_name, {}) or {"files": {}},
        )
        written.append(target)

    if hosts_dir.exists():
        for stale in sorted(hosts_dir.glob("*.yaml")):
            if stale.stem not in desired_hosts:
                stale.unlink()
    return written


def save_dotclirc(config: MappingLike, path: Path | None = None) -> list[Path]:
    """Write a complete split Dotclirc transaction and remove stale authority."""
    config_path = Path(path or config_file())
    transaction = _Transaction(config_path)
    try:
        written = _write_all_fragments(config, config_path)
        config_path.unlink(missing_ok=True)
    except BaseException:
        transaction.rollback()
        raise
    finally:
        transaction.close()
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

    transaction = _Transaction(config_path)
    try:
        if not dotclirc_fragments_exist(config_path) and config_path.exists():
            _write_all_fragments(config, config_path)
            config_path.unlink(missing_ok=True)
        else:
            dump_yaml(target, data)
    except BaseException:
        transaction.rollback()
        raise
    finally:
        transaction.close()
    return target


def split_dotclirc(
    path: Path | None = None,
    legacy_paths: Iterable[Path] | None = None,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """Split/reconcile Dotclirc with explicit force handling for mixed state."""
    config_path = Path(path or config_file())
    fragments_exist = dotclirc_fragments_exist(config_path)
    mixed = config_path.exists() and fragments_exist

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
