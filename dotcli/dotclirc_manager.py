"""Compatibility wrapper around the dotclirc service layer."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable, MutableMapping

from dotcli.config_io import dump_yaml
from dotcli.errors import NotFoundError, ValidationError
from dotcli.services.dotclirc import (
    dotclirc_common_file,
    dotclirc_dir,
    dotclirc_fragments_exist,
    dotclirc_host_file,
    dotclirc_hosts_dir,
    load_dotclirc as _service_load_dotclirc,
    save_dotclirc_fragment as _service_save_dotclirc_fragment,
)

MappingLike = MutableMapping[str, Any]


def _legacy_value_error(exc: Exception) -> ValueError:
    return ValueError(str(exc))


def load_dotclirc(path: Path | None = None, legacy_paths: Iterable[Path] | None = None) -> dict[str, Any]:
    try:
        return _service_load_dotclirc(path, legacy_paths)
    except (ValidationError, NotFoundError) as exc:
        raise _legacy_value_error(exc) from exc


def save_dotclirc_fragment(
    config: MappingLike,
    scope: str,
    host: str | None = None,
    path: Path | None = None,
) -> Path:
    try:
        return _service_save_dotclirc_fragment(config, scope, host, path)
    except ValidationError as exc:
        raise _legacy_value_error(exc) from exc


def save_dotclirc(config: MappingLike, path: Path | None = None) -> list[Path]:
    config_path = path
    if config_path is None:
        from dotcli.paths import config_file
        config_path = config_file()

    common_target = dotclirc_common_file(config_path)
    dump_yaml(common_target, config.get("common", {}) or {})
    written = [common_target]
    for host_name in sorted((config.get("hosts", {}) or {}).keys()):
        target = dotclirc_host_file(host_name, config_path)
        dump_yaml(target, (config.get("hosts", {}) or {}).get(host_name, {}) or {"files": {}})
        written.append(target)
    return written


def remove_dotclirc_host_fragment(host: str, path: Path | None = None) -> Path:
    target = dotclirc_host_file(host, path)
    if not target.exists():
        raise FileNotFoundError(str(target))
    target.unlink()
    return target


def split_dotclirc(path: Path | None = None, legacy_paths: Iterable[Path] | None = None) -> dict[str, Any]:
    config = load_dotclirc(path, legacy_paths)
    config_path = path
    if config_path is None:
        from dotcli.paths import config_file
        config_path = config_file()

    written = save_dotclirc(config, config_path)
    if config_path.exists():
        config_path.unlink()

    return {
        "config": config,
        "written": written,
        "host_count": len((config.get("hosts", {}) or {}).keys()),
    }


__all__ = [
    "MappingLike",
    "dotclirc_common_file",
    "dotclirc_dir",
    "dotclirc_fragments_exist",
    "dotclirc_host_file",
    "dotclirc_hosts_dir",
    "load_dotclirc",
    "remove_dotclirc_host_fragment",
    "save_dotclirc",
    "save_dotclirc_fragment",
    "split_dotclirc",
]
