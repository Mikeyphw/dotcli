"""Compatibility wrapper around the dotclirc service layer."""

from __future__ import annotations

from collections.abc import Iterable, MutableMapping
from pathlib import Path
from typing import Any

from dotcli.errors import NotFoundError, ValidationError
from dotcli.services.dotclirc import (
    dotclirc_common_file,
    dotclirc_dir,
    dotclirc_fragments_exist,
    dotclirc_host_file,
    dotclirc_hosts_dir,
)
from dotcli.services.dotclirc import (
    load_dotclirc as _service_load_dotclirc,
)
from dotcli.services.dotclirc import (
    save_dotclirc as _service_save_dotclirc,
)
from dotcli.services.dotclirc import (
    save_dotclirc_fragment as _service_save_dotclirc_fragment,
)
from dotcli.services.dotclirc import (
    split_dotclirc as _service_split_dotclirc,
)

MappingLike = MutableMapping[str, Any]


def _legacy_value_error(exc: Exception) -> ValueError:
    return ValueError(str(exc))


def load_dotclirc(
    path: Path | None = None, legacy_paths: Iterable[Path] | None = None
) -> dict[str, Any]:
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
    try:
        return _service_save_dotclirc(config, path)
    except ValidationError as exc:
        raise _legacy_value_error(exc) from exc


def remove_dotclirc_host_fragment(host: str, path: Path | None = None) -> Path:
    target = dotclirc_host_file(host, path)
    if not target.exists():
        raise FileNotFoundError(str(target))
    from .asset_transactions import transaction_unlink

    transaction_unlink(target)
    return target


def split_dotclirc(
    path: Path | None = None,
    legacy_paths: Iterable[Path] | None = None,
    *,
    force: bool = False,
) -> dict[str, Any]:
    try:
        return _service_split_dotclirc(path, legacy_paths, force=force)
    except ValidationError as exc:
        raise _legacy_value_error(exc) from exc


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
