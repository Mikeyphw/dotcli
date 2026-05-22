"""Canonical dotclirc fragment loading and writing."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable, MutableMapping

from .config_io import dump_yaml, load_validated_yaml_with_legacy_migration, load_yaml
from .config_validation import format_config_error, validate_dotclirc_config
from .paths import config_file, legacy_config_files

MappingLike = MutableMapping[str, Any]


def dotclirc_dir(path: Path | None = None) -> Path:
    """Return the fragment directory for a dotclirc YAML path."""
    return (path or config_file()).with_suffix("")


def dotclirc_common_file(path: Path | None = None) -> Path:
    return dotclirc_dir(path) / "common.yaml"


def dotclirc_hosts_dir(path: Path | None = None) -> Path:
    return dotclirc_dir(path) / "hosts"


def dotclirc_host_file(host: str, path: Path | None = None) -> Path:
    return dotclirc_hosts_dir(path) / f"{host}.yaml"


def dotclirc_fragments_exist(path: Path | None = None) -> bool:
    common_path = dotclirc_common_file(path)
    hosts_path = dotclirc_hosts_dir(path)
    return common_path.exists() or (hosts_path.exists() and any(hosts_path.glob("*.yaml")))


def _format_and_raise(exc: Exception, path: Path) -> None:
    raise ValueError(format_config_error(exc, path)) from exc


def _load_fragment(path: Path) -> MappingLike:
    try:
        return load_yaml(path)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        _format_and_raise(exc, path)


def _legacy_paths(paths: Iterable[Path] | None) -> list[Path]:
    return list(paths) if paths is not None else legacy_config_files()


def load_dotclirc(path: Path | None = None, legacy_paths: Iterable[Path] | None = None) -> dict[str, Any]:
    """Load dotclirc as the merged legacy shape: {"common": ..., "hosts": ...}."""
    config_path = path or config_file()
    fragments_dir = dotclirc_dir(config_path)
    if not dotclirc_fragments_exist(config_path):
        try:
            data = load_validated_yaml_with_legacy_migration(
                config_path,
                _legacy_paths(legacy_paths),
                validate_dotclirc_config,
            )
        except (FileNotFoundError, OSError, RuntimeError, TypeError, ValueError) as exc:
            _format_and_raise(exc, config_path)
        return dict(data)

    merged: dict[str, Any] = {"common": {}, "hosts": {}}
    common_path = dotclirc_common_file(config_path)
    if common_path.exists():
        common_data = _load_fragment(common_path)
        try:
            validate_dotclirc_config({"common": common_data, "hosts": {}}, common_path)
        except (TypeError, ValueError) as exc:
            _format_and_raise(exc, common_path)
        merged["common"] = common_data

    hosts_path = dotclirc_hosts_dir(config_path)
    if hosts_path.exists():
        for host_path in sorted(hosts_path.glob("*.yaml")):
            host_name = host_path.stem
            host_data = _load_fragment(host_path)
            try:
                validate_dotclirc_config({"common": {}, "hosts": {host_name: host_data}}, host_path)
            except (TypeError, ValueError) as exc:
                _format_and_raise(exc, host_path)
            merged["hosts"][host_name] = host_data

    try:
        validate_dotclirc_config(merged, fragments_dir)
    except (TypeError, ValueError) as exc:
        _format_and_raise(exc, fragments_dir)
    return merged


def save_dotclirc_fragment(
    config: MappingLike,
    scope: str,
    host: str | None = None,
    path: Path | None = None,
) -> Path:
    """Write only common.yaml or one hosts/<host>.yaml fragment."""
    config_path = path or config_file()
    had_fragments = dotclirc_fragments_exist(config_path)
    try:
        validate_dotclirc_config(config, dotclirc_dir(config_path))
    except (TypeError, ValueError) as exc:
        _format_and_raise(exc, dotclirc_dir(config_path))

    if scope == "common":
        target = dotclirc_common_file(config_path)
        data = config.get("common", {}) or {}
    elif scope == "host":
        if not host:
            raise ValueError("host is required when saving a host dotclirc fragment")
        target = dotclirc_host_file(host, config_path)
        hosts = config.get("hosts", {}) or {}
        data = hosts.get(host, {}) or {"files": {}}
    else:
        raise ValueError("scope must be 'common' or 'host'")

    if not had_fragments and config_path.exists():
        _write_all_fragments(config, config_path)
        return target

    dump_yaml(target, data)
    return target


def _write_all_fragments(config: MappingLike, config_path: Path) -> list[Path]:
    written = [dotclirc_common_file(config_path)]
    dump_yaml(written[0], config.get("common", {}) or {})
    for host_name in sorted((config.get("hosts", {}) or {}).keys()):
        target = dotclirc_host_file(host_name, config_path)
        dump_yaml(target, (config.get("hosts", {}) or {}).get(host_name, {}) or {"files": {}})
        written.append(target)
    return written


def save_dotclirc(config: MappingLike, path: Path | None = None) -> list[Path]:
    """Write all canonical fragments for a merged dotclirc config."""
    config_path = path or config_file()
    try:
        validate_dotclirc_config(config, dotclirc_dir(config_path))
    except (TypeError, ValueError) as exc:
        _format_and_raise(exc, dotclirc_dir(config_path))

    return _write_all_fragments(config, config_path)


def remove_dotclirc_host_fragment(host: str, path: Path | None = None) -> Path:
    target = dotclirc_host_file(host, path or config_file())
    if target.exists():
        target.unlink()
    return target


def split_dotclirc(force: bool = False, path: Path | None = None, legacy_paths: Iterable[Path] | None = None) -> dict[str, Any]:
    """Migrate legacy dotclirc.yaml into canonical fragments and delete it."""
    config_path = path or config_file()
    if dotclirc_fragments_exist(config_path) and not force:
        raise ValueError(f"dotclirc fragments already exist under {dotclirc_dir(config_path)}; use --force to overwrite")
    if not config_path.exists():
        raise FileNotFoundError(f"No legacy dotclirc file found at {config_path}")

    try:
        config = load_validated_yaml_with_legacy_migration(
            config_path,
            _legacy_paths(legacy_paths),
            validate_dotclirc_config,
        )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        _format_and_raise(exc, config_path)

    written = save_dotclirc(config, config_path)
    reloaded = load_dotclirc(config_path, legacy_paths=[])
    try:
        validate_dotclirc_config(reloaded, dotclirc_dir(config_path))
    except (TypeError, ValueError) as exc:
        _format_and_raise(exc, dotclirc_dir(config_path))

    config_path.unlink()
    return {
        "config": reloaded,
        "legacy_path": config_path,
        "fragments_dir": dotclirc_dir(config_path),
        "written": written,
        "host_count": len(reloaded.get("hosts", {}) or {}),
    }
