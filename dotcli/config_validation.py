"""
Schema validation helpers for user-authored configuration files.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, MutableMapping, Sequence

MappingLike = MutableMapping[str, Any]

HOST_ALLOWED_KEYS = {"enabled", "ssh_host", "chroot_path", "files", "kind", "wake_method", "wake_port", "ip", "port", "user", "home"}
DOTIGNORE_ALLOWED_TOP_LEVEL_KEYS = {"common", "hosts"}
DOTIGNORE_ALLOWED_SECTION_KEYS = {"mapping", "sourcing"}
DOTCLIRC_ALLOWED_TOP_LEVEL_KEYS = {"common", "hosts"}
DOTCLIRC_ALLOWED_FILE_KEYS = {
    "target",
    "type",
    "ignore_hosts",
    "only_hosts",
    "exclude_hosts",
    "executable",
    "category",
    "sourced",
    "order",
    "phase",
}


def _mapping(value: Any, where: str) -> MappingLike:
    if not isinstance(value, MutableMapping):
        raise ValueError(f"{where} must be a mapping, got {type(value).__name__}")
    return value


def _optional_mapping(value: Any, where: str) -> MappingLike:
    if value is None:
        return {}
    return _mapping(value, where)


def _string_list(value: Any, where: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise ValueError(f"{where} must be a list of strings")
    items = list(value)
    if not all(isinstance(item, str) for item in items):
        raise ValueError(f"{where} must contain only strings")
    return items


def _optional_bool(value: Any, where: str) -> None:
    if value is not None and not isinstance(value, bool):
        raise ValueError(f"{where} must be a boolean")


def _optional_string(value: Any, where: str) -> None:
    if value is not None and not isinstance(value, str):
        raise ValueError(f"{where} must be a string")


def _optional_int(value: Any, where: str) -> None:
    if value is not None and not isinstance(value, int):
        raise ValueError(f"{where} must be an integer")


def _reject_unknown_keys(mapping: MappingLike, allowed_keys: set[str], where: str) -> None:
    unknown = sorted(str(key) for key in mapping.keys() if key not in allowed_keys)
    if unknown:
        allowed = ", ".join(sorted(allowed_keys))
        raise ValueError(f"{where} contains unknown keys: {', '.join(unknown)}. Allowed keys: {allowed}")


def format_config_error(exc: Exception, path: Path | None = None) -> str:
    location = f" in {path}" if path is not None else ""
    message = str(exc).strip() or exc.__class__.__name__
    return f"Invalid configuration{location}: {message}"


def validate_hosts_config(data: MappingLike, path: Path) -> MappingLike:
    for host_name, host_value in data.items():
        host_mapping = _mapping(host_value, f"{path}:{host_name}")
        _reject_unknown_keys(host_mapping, HOST_ALLOWED_KEYS, f"{path}:{host_name}")
        _optional_bool(host_mapping.get("enabled"), f"{path}:{host_name}.enabled")
        _optional_string(host_mapping.get("ssh_host"), f"{path}:{host_name}.ssh_host")
        _optional_string(host_mapping.get("chroot_path"), f"{path}:{host_name}.chroot_path")
        _optional_string(host_mapping.get("kind"), f"{path}:{host_name}.kind")
        _optional_string(host_mapping.get("wake_method"), f"{path}:{host_name}.wake_method")
        _optional_int(host_mapping.get("wake_port"), f"{path}:{host_name}.wake_port")
        _optional_string(host_mapping.get("ip"), f"{path}:{host_name}.ip")
        _optional_int(host_mapping.get("port"), f"{path}:{host_name}.port")
        _optional_string(host_mapping.get("user"), f"{path}:{host_name}.user")
        _optional_string(host_mapping.get("home"), f"{path}:{host_name}.home")
        files = host_mapping.get("files")
        if files is not None:
            _mapping(files, f"{path}:{host_name}.files")
    return data


def validate_dotignore_config(data: MappingLike, path: Path) -> MappingLike:
    _reject_unknown_keys(data, DOTIGNORE_ALLOWED_TOP_LEVEL_KEYS, str(path))

    common = _optional_mapping(data.get("common"), f"{path}:common")
    _reject_unknown_keys(common, DOTIGNORE_ALLOWED_SECTION_KEYS, f"{path}:common")
    _string_list(common.get("mapping"), f"{path}:common.mapping")
    _string_list(common.get("sourcing"), f"{path}:common.sourcing")

    hosts = _optional_mapping(data.get("hosts"), f"{path}:hosts")
    for host_name, host_value in hosts.items():
        host_mapping = _mapping(host_value, f"{path}:hosts.{host_name}")
        _reject_unknown_keys(host_mapping, DOTIGNORE_ALLOWED_SECTION_KEYS, f"{path}:hosts.{host_name}")
        _string_list(host_mapping.get("mapping"), f"{path}:hosts.{host_name}.mapping")
        _string_list(host_mapping.get("sourcing"), f"{path}:hosts.{host_name}.sourcing")
    return data


def _validate_file_entry(entry: Any, where: str) -> None:
    if isinstance(entry, str):
        return
    entry_mapping = _mapping(entry, where)
    _reject_unknown_keys(entry_mapping, DOTCLIRC_ALLOWED_FILE_KEYS, where)
    target = entry_mapping.get("target")
    if target is not None and not isinstance(target, str):
        raise ValueError(f"{where}.target must be a string or null")
    entry_type = entry_mapping.get("type")
    if entry_type is not None and entry_type not in {"file", "dir"}:
        raise ValueError(f"{where}.type must be 'file' or 'dir'")
    _string_list(entry_mapping.get("ignore_hosts"), f"{where}.ignore_hosts")
    _string_list(entry_mapping.get("only_hosts"), f"{where}.only_hosts")
    _string_list(entry_mapping.get("exclude_hosts"), f"{where}.exclude_hosts")
    _optional_bool(entry_mapping.get("executable"), f"{where}.executable")
    _optional_bool(entry_mapping.get("sourced"), f"{where}.sourced")
    _optional_string(entry_mapping.get("category"), f"{where}.category")
    _optional_int(entry_mapping.get("order"), f"{where}.order")
    _optional_string(entry_mapping.get("phase"), f"{where}.phase")


def _validate_file_map(files: Any, where: str) -> None:
    files_mapping = _mapping(files, where)
    for rel_path, entry in files_mapping.items():
        if not isinstance(rel_path, str):
            raise ValueError(f"{where} keys must be strings")
        _validate_file_entry(entry, f"{where}.{rel_path}")


def validate_dotclirc_config(data: MappingLike, path: Path) -> MappingLike:
    _reject_unknown_keys(data, DOTCLIRC_ALLOWED_TOP_LEVEL_KEYS, str(path))

    common = _optional_mapping(data.get("common"), f"{path}:common")
    _validate_file_map(common, f"{path}:common")

    hosts = _optional_mapping(data.get("hosts"), f"{path}:hosts")
    for host_name, host_value in hosts.items():
        host_mapping = _mapping(host_value, f"{path}:hosts.{host_name}")
        _reject_unknown_keys(host_mapping, HOST_ALLOWED_KEYS, f"{path}:hosts.{host_name}")
        files = host_mapping.get("files")
        if files is None:
            files = {
                key: value
                for key, value in host_mapping.items()
                if key not in {"enabled", "ssh_host", "chroot_path", "kind", "wake_method"}
            }
        _validate_file_map(files, f"{path}:hosts.{host_name}.files")
        _optional_bool(host_mapping.get("enabled"), f"{path}:hosts.{host_name}.enabled")
        _optional_string(host_mapping.get("ssh_host"), f"{path}:hosts.{host_name}.ssh_host")
        _optional_string(host_mapping.get("chroot_path"), f"{path}:hosts.{host_name}.chroot_path")
        _optional_string(host_mapping.get("kind"), f"{path}:hosts.{host_name}.kind")
        _optional_string(host_mapping.get("wake_method"), f"{path}:hosts.{host_name}.wake_method")
    return data


ZSH_TOP_LEVEL_KEYS = {"groups"}
ZSH_GROUP_ALLOWED_KEYS = {"enabled", "description", "phase", "only_hosts", "exclude_hosts", "plugins"}
ZSH_PLUGIN_ALLOWED_KEYS = {
    "plugin",
    "enabled",
    "ice",
    "only_hosts",
    "exclude_hosts",
    "phase",
    "atload",
    "atinit",
    "from",
}


def validate_zsh_plugins_config(data: MappingLike, path: Path) -> MappingLike:
    _reject_unknown_keys(data, ZSH_TOP_LEVEL_KEYS, str(path))
    groups = _optional_mapping(data.get("groups"), f"{path}:groups")
    for group_name, group_value in groups.items():
        group_mapping = _mapping(group_value, f"{path}:groups.{group_name}")
        _reject_unknown_keys(group_mapping, ZSH_GROUP_ALLOWED_KEYS, f"{path}:groups.{group_name}")
        _optional_bool(group_mapping.get("enabled"), f"{path}:groups.{group_name}.enabled")
        _optional_string(group_mapping.get("description"), f"{path}:groups.{group_name}.description")
        _optional_string(group_mapping.get("phase"), f"{path}:groups.{group_name}.phase")
        _string_list(group_mapping.get("only_hosts"), f"{path}:groups.{group_name}.only_hosts")
        _string_list(group_mapping.get("exclude_hosts"), f"{path}:groups.{group_name}.exclude_hosts")
        plugins = group_mapping.get("plugins")
        if plugins is None:
            continue
        if not isinstance(plugins, Sequence) or isinstance(plugins, (str, bytes)):
            raise ValueError(f"{path}:groups.{group_name}.plugins must be a list")
        for index, plugin_value in enumerate(plugins):
            plugin_mapping = _mapping(plugin_value, f"{path}:groups.{group_name}.plugins[{index}]")
            _reject_unknown_keys(plugin_mapping, ZSH_PLUGIN_ALLOWED_KEYS, f"{path}:groups.{group_name}.plugins[{index}]")
            plugin_name = plugin_mapping.get("plugin")
            if not isinstance(plugin_name, str) or not plugin_name.strip():
                raise ValueError(f"{path}:groups.{group_name}.plugins[{index}].plugin must be a non-empty string")
            _optional_bool(plugin_mapping.get("enabled"), f"{path}:groups.{group_name}.plugins[{index}].enabled")
            _string_list(plugin_mapping.get("only_hosts"), f"{path}:groups.{group_name}.plugins[{index}].only_hosts")
            _string_list(plugin_mapping.get("exclude_hosts"), f"{path}:groups.{group_name}.plugins[{index}].exclude_hosts")
            _optional_string(plugin_mapping.get("phase"), f"{path}:groups.{group_name}.plugins[{index}].phase")
            _optional_string(plugin_mapping.get("atload"), f"{path}:groups.{group_name}.plugins[{index}].atload")
            _optional_string(plugin_mapping.get("atinit"), f"{path}:groups.{group_name}.plugins[{index}].atinit")
            _optional_string(plugin_mapping.get("from"), f"{path}:groups.{group_name}.plugins[{index}].from")
            ice = plugin_mapping.get("ice")
            if ice is not None:
                _string_list(ice, f"{path}:groups.{group_name}.plugins[{index}].ice")
    return data
