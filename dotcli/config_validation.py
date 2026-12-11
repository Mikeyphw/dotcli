"""
Schema validation helpers for user-authored configuration files.
"""

from __future__ import annotations

from collections.abc import MutableMapping, Sequence
from functools import wraps
from pathlib import Path
from typing import Any

from .config_io import validate_document_tree
from .invariants import (
    safe_relative_path,
    validate_context_id,
    validate_host_id,
    validate_host_identities,
    validate_host_kind,
    validate_name_component,
    validate_plugin_id,
    validate_port,
    validate_shell_variable,
    validate_tool_id,
    validate_wake_method,
)

MappingLike = MutableMapping[str, Any]

HOST_ALLOWED_KEYS = {
    "enabled",
    "ssh_host",
    "chroot_path",
    "files",
    "kind",
    "wake_method",
    "wake_port",
    "ip",
    "port",
    "user",
    "home",
}
DOTIGNORE_ALLOWED_TOP_LEVEL_KEYS = {"common", "hosts"}
DOTIGNORE_ALLOWED_SECTION_KEYS = {"mapping", "sourcing"}
DOTCLIRC_ALLOWED_TOP_LEVEL_KEYS = {"common", "hosts"}
DOTCLIRC_ALLOWED_FILE_KEYS = {
    "target",
    "type",
    "ignore_hosts",
    "only_hosts",
    "exclude_hosts",
    "contexts",
    "exclude_contexts",
    "executable",
    "category",
    "sourced",
    "order",
    "phase",
    "provenance",
}

DOTCLIRC_CATEGORY_VALUES = {"sourcing", "home_sourcing"}
DOTCLIRC_PHASE_VALUES = {
    "pre_init",
    "init",
    "post_init",
    "completion",
    "pre_zinit",
    "zinit_init",
    "post_zinit",
    "post_completion",
}


def _schema_document(validator):
    @wraps(validator)
    def validate(data: MappingLike, path: Path) -> MappingLike:
        _mapping(data, str(path))
        validate_document_tree(data, path)
        return validator(data, path)

    return validate


def _require_document_type(condition: bool, message: str) -> None:
    """Schema type errors are invalid document values, not caller type errors."""
    if not condition:
        raise ValueError(message)


def _mapping(value: Any, where: str) -> MappingLike:
    _require_document_type(
        isinstance(value, MutableMapping),
        f"{where} must be a mapping, got {type(value).__name__}",
    )
    return value


def _optional_mapping(value: Any, where: str) -> MappingLike:
    if value is None:
        return {}
    return _mapping(value, where)


def _string_list(value: Any, where: str) -> list[str]:
    if value is None:
        return []
    _require_document_type(
        isinstance(value, Sequence) and not isinstance(value, (str, bytes)),
        f"{where} must be a list of strings",
    )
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
    if value is not None and (not isinstance(value, int) or isinstance(value, bool)):
        raise ValueError(f"{where} must be an integer")


def _optional_port(value: Any, where: str) -> None:
    validate_port(value, where, optional=True)


def _reject_unknown_keys(
    mapping: MappingLike, allowed_keys: set[str], where: str
) -> None:
    unknown = sorted(str(key) for key in mapping if key not in allowed_keys)
    if unknown:
        allowed = ", ".join(sorted(allowed_keys))
        raise ValueError(
            f"{where} contains unknown keys: {', '.join(unknown)}. Allowed keys: {allowed}"
        )


def format_config_error(exc: Exception, path: Path | None = None) -> str:
    location = f" in {path}" if path is not None else ""
    message = str(exc).strip() or exc.__class__.__name__
    return f"Invalid configuration{location}: {message}"


@_schema_document
def validate_hosts_config(data: MappingLike, path: Path) -> MappingLike:
    validate_host_identities(data, str(path))
    for host_name, host_value in data.items():
        validate_host_id(host_name, f"{path} host")
        host_mapping = _mapping(host_value, f"{path}:{host_name}")
        _reject_unknown_keys(host_mapping, HOST_ALLOWED_KEYS, f"{path}:{host_name}")
        _optional_bool(host_mapping.get("enabled"), f"{path}:{host_name}.enabled")
        _optional_string(host_mapping.get("ssh_host"), f"{path}:{host_name}.ssh_host")
        _optional_string(
            host_mapping.get("chroot_path"), f"{path}:{host_name}.chroot_path"
        )
        if host_mapping.get("kind") is not None:
            validate_host_kind(host_mapping.get("kind"), f"{path}:{host_name}.kind")
        if host_mapping.get("wake_method") is not None:
            validate_wake_method(
                host_mapping.get("wake_method"), f"{path}:{host_name}.wake_method"
            )
        _optional_port(host_mapping.get("wake_port"), f"{path}:{host_name}.wake_port")
        _optional_string(host_mapping.get("ip"), f"{path}:{host_name}.ip")
        _optional_port(host_mapping.get("port"), f"{path}:{host_name}.port")
        _optional_string(host_mapping.get("user"), f"{path}:{host_name}.user")
        _optional_string(host_mapping.get("home"), f"{path}:{host_name}.home")
        files = host_mapping.get("files")
        if files is not None:
            _validate_file_map(files, f"{path}:{host_name}.files")
    return data


@_schema_document
def validate_dotignore_config(data: MappingLike, path: Path) -> MappingLike:
    _reject_unknown_keys(data, DOTIGNORE_ALLOWED_TOP_LEVEL_KEYS, str(path))

    common = _optional_mapping(data.get("common"), f"{path}:common")
    _reject_unknown_keys(common, DOTIGNORE_ALLOWED_SECTION_KEYS, f"{path}:common")
    _string_list(common.get("mapping"), f"{path}:common.mapping")
    _string_list(common.get("sourcing"), f"{path}:common.sourcing")

    hosts = _optional_mapping(data.get("hosts"), f"{path}:hosts")
    validate_host_identities(hosts, f"{path}:hosts")
    for host_name, host_value in hosts.items():
        validate_host_id(host_name, f"{path}:hosts key")
        host_mapping = _mapping(host_value, f"{path}:hosts.{host_name}")
        _reject_unknown_keys(
            host_mapping, DOTIGNORE_ALLOWED_SECTION_KEYS, f"{path}:hosts.{host_name}"
        )
        _string_list(host_mapping.get("mapping"), f"{path}:hosts.{host_name}.mapping")
        _string_list(host_mapping.get("sourcing"), f"{path}:hosts.{host_name}.sourcing")
    return data


def _validate_host_list(value: Any, where: str) -> None:
    for host in _string_list(value, where):
        validate_host_id(host, where)


def _validate_context_list(value: Any, where: str) -> None:
    for context in _string_list(value, where):
        validate_context_id(context, where)


def _optional_category(value: Any, where: str) -> None:
    if value is None:
        return
    if not isinstance(value, str) or value not in DOTCLIRC_CATEGORY_VALUES:
        allowed = ", ".join(sorted(DOTCLIRC_CATEGORY_VALUES))
        raise ValueError(f"{where} must be one of: {allowed}")


def _optional_dotclirc_phase(value: Any, where: str) -> None:
    if value is None:
        return
    if not isinstance(value, str) or value not in DOTCLIRC_PHASE_VALUES:
        allowed = ", ".join(sorted(DOTCLIRC_PHASE_VALUES))
        raise ValueError(f"{where} must be one of: {allowed}")


def _validate_file_entry(entry: Any, where: str) -> None:
    if isinstance(entry, str):
        safe_relative_path(entry, where)
        return
    entry_mapping = _mapping(entry, where)
    _reject_unknown_keys(entry_mapping, DOTCLIRC_ALLOWED_FILE_KEYS, where)
    target = entry_mapping.get("target")
    if target is not None:
        if not isinstance(target, str):
            raise ValueError(f"{where}.target must be a string or null")
        safe_relative_path(target, f"{where}.target")
    entry_type = entry_mapping.get("type")
    if entry_type is not None and (
        not isinstance(entry_type, str) or entry_type not in {"file", "dir"}
    ):
        raise ValueError(f"{where}.type must be 'file' or 'dir'")
    _validate_host_list(entry_mapping.get("ignore_hosts"), f"{where}.ignore_hosts")
    _validate_host_list(entry_mapping.get("only_hosts"), f"{where}.only_hosts")
    _validate_host_list(entry_mapping.get("exclude_hosts"), f"{where}.exclude_hosts")
    _validate_context_list(entry_mapping.get("contexts"), f"{where}.contexts")
    _validate_context_list(
        entry_mapping.get("exclude_contexts"), f"{where}.exclude_contexts"
    )
    _optional_bool(entry_mapping.get("executable"), f"{where}.executable")
    _optional_bool(entry_mapping.get("sourced"), f"{where}.sourced")
    _optional_category(entry_mapping.get("category"), f"{where}.category")
    _optional_int(entry_mapping.get("order"), f"{where}.order")
    _optional_dotclirc_phase(entry_mapping.get("phase"), f"{where}.phase")
    if "provenance" in entry_mapping and entry_mapping["provenance"] not in (
        "generated",
        "explicit",
    ):
        raise ValueError(f"{where}.provenance must be generated or explicit")


def _validate_file_map(files: Any, where: str) -> None:
    files_mapping = _mapping(files, where)
    for rel_path, entry in files_mapping.items():
        _require_document_type(
            isinstance(rel_path, str), f"{where} keys must be strings"
        )
        safe_relative_path(rel_path, f"{where} key")
        _validate_file_entry(entry, f"{where}.{rel_path}")


@_schema_document
def validate_dotclirc_config(data: MappingLike, path: Path) -> MappingLike:
    _reject_unknown_keys(data, DOTCLIRC_ALLOWED_TOP_LEVEL_KEYS, str(path))

    common = _optional_mapping(data.get("common"), f"{path}:common")
    _validate_file_map(common, f"{path}:common")

    hosts = _optional_mapping(data.get("hosts"), f"{path}:hosts")
    validate_host_identities(hosts, f"{path}:hosts")
    for host_name, host_value in hosts.items():
        validate_host_id(host_name, f"{path}:hosts key")
        host_mapping = _mapping(host_value, f"{path}:hosts.{host_name}")
        _reject_unknown_keys(
            host_mapping, HOST_ALLOWED_KEYS, f"{path}:hosts.{host_name}"
        )
        files = host_mapping.get("files")
        if files is None:
            files = {
                key: value
                for key, value in host_mapping.items()
                if key
                not in {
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
            }
        _validate_file_map(files, f"{path}:hosts.{host_name}.files")
        _optional_bool(host_mapping.get("enabled"), f"{path}:hosts.{host_name}.enabled")
        _optional_string(
            host_mapping.get("ssh_host"), f"{path}:hosts.{host_name}.ssh_host"
        )
        _optional_string(
            host_mapping.get("chroot_path"), f"{path}:hosts.{host_name}.chroot_path"
        )
        if host_mapping.get("kind") is not None:
            validate_host_kind(
                host_mapping.get("kind"), f"{path}:hosts.{host_name}.kind"
            )
        if host_mapping.get("wake_method") is not None:
            validate_wake_method(
                host_mapping.get("wake_method"), f"{path}:hosts.{host_name}.wake_method"
            )
        _optional_port(
            host_mapping.get("wake_port"), f"{path}:hosts.{host_name}.wake_port"
        )
        _optional_string(host_mapping.get("ip"), f"{path}:hosts.{host_name}.ip")
        _optional_port(host_mapping.get("port"), f"{path}:hosts.{host_name}.port")
        _optional_string(host_mapping.get("user"), f"{path}:hosts.{host_name}.user")
        _optional_string(host_mapping.get("home"), f"{path}:hosts.{host_name}.home")
    return data


ZSH_PHASES = {"pre_init", "init", "post_init", "completion"}
ZSH_TOP_LEVEL_KEYS = {"mode", "default_group", "groups"}
ZSH_GROUP_ALLOWED_KEYS = {
    "enabled",
    "description",
    "phase",
    "order",
    "only_hosts",
    "exclude_hosts",
    "contexts",
    "exclude_contexts",
    "plugins",
}
ZSH_PLUGIN_ZINIT_ALLOWED_KEYS = {
    "lucid",
    "wait",
    "blockf",
    "atinit",
    "atload",
    "compile",
    "from",
    "depth",
    "ice",
}
ZSH_PLUGIN_ALLOWED_KEYS = {
    "plugin",
    "enabled",
    "order",
    "zinit",
    "ice",
    "only_hosts",
    "exclude_hosts",
    "contexts",
    "exclude_contexts",
    "phase",
    "detect",
    "source_files",
}
ZSH_PLUGIN_DETECT_KEYS = {"command", "files", "env"}
TOOLS_TOP_LEVEL_KEYS = {"tools"}
TOOLS_ENTRY_KEYS = {
    "enabled",
    "description",
    "only_hosts",
    "exclude_hosts",
    "contexts",
    "exclude_contexts",
    "phase",
    "order",
    "detect",
    "install",
    "uninstall",
    "update",
    "binary_url",
    "script_url",
    "init",
}
TOOLS_DETECT_KEYS = {"command", "files"}
TOOLS_COMMAND_KEYS = {"command"}
TOOLS_INIT_KEYS = {
    "mode",
    "command",
    "args",
    "file",
    "exports",
    "use_smartcache",
    "raw",
}
TOOLS_INIT_MODES = {"eval", "source_file", "export", "path", "function", "raw"}
BINARIES_TOP_LEVEL_KEYS = {"binaries"}
BINARIES_ENTRY_KEYS = {
    "asset_kind",
    "enabled",
    "scope",
    "host",
    "source_path",
    "target_name",
    "description",
    "kind",
    "language",
    "interpreter",
    "completion",
    "build",
    "update",
    "doctor",
    "backup",
    "tags",
    "aliases",
    "completion_name",
    "disabled_reason",
    "requires_commands",
    "optional_commands",
    "requires_python",
    "requires_commands_by_mode",
}
BINARIES_ASSET_KIND_VALUES = {"binary", "completion_only"}
BINARIES_SCOPE_VALUES = {"common", "host"}
BINARIES_KIND_VALUES = {"script", "binary", "wrapper", "symlink", "completion"}
BINARIES_COMPLETION_KEYS = {"enabled", "path", "kind", "generated_by"}
BINARIES_BACKUP_KEYS = {"local", "git_safety_ref"}
BINARIES_COMMAND_KEYS = {"command"}
COMPLETIONS_TOP_LEVEL_KEYS = {"completions"}
COMPLETIONS_SCOPE_VALUES = {"common", "host"}
COMPLETIONS_KIND_VALUES = {"zsh", "bash", "fish", "generated"}
COMPLETIONS_ENTRY_KEYS = {
    "enabled",
    "scope",
    "host",
    "target_name",
    "source_path",
    "kind",
    "description",
    "tags",
    "aliases",
    "generated_by",
    "binary",
    "contexts",
    "exclude_contexts",
}
SHELL_ASSET_SCOPE_VALUES = {"common", "pc-common", "host"}
SHELL_ASSET_COMMON_KEYS = {
    "enabled",
    "scope",
    "host",
    "contexts",
    "exclude_contexts",
    "description",
    "tags",
    "order",
}
ALIASES_TOP_LEVEL_KEYS = {"aliases"}
ALIASES_ENTRY_KEYS = SHELL_ASSET_COMMON_KEYS | {"name", "value"}
ENV_TOP_LEVEL_KEYS = {"env"}
ENV_ENTRY_KEYS = SHELL_ASSET_COMMON_KEYS | {"name", "value", "secret_ref", "export"}
FUNCTIONS_TOP_LEVEL_KEYS = {"functions"}
FUNCTIONS_ENTRY_KEYS = SHELL_ASSET_COMMON_KEYS | {"name", "body", "style", "shell"}
FUNCTION_STYLE_VALUES = {"inline", "block"}
ENV_SECRETS_TOP_LEVEL_KEYS = {"secrets"}
WARNINGS_TOP_LEVEL_KEYS = {"warnings"}
WARNINGS_LEVEL_VALUES = {"warning", "info", "error", "off"}


def _optional_phase(value: Any, where: str) -> None:
    if value is None:
        return
    if not isinstance(value, str) or value not in ZSH_PHASES:
        allowed = ", ".join(sorted(ZSH_PHASES))
        raise ValueError(f"{where} must be one of: {allowed}")


def _validate_zinit_mapping(value: Any, where: str) -> None:
    mapping = _mapping(value, where)
    _reject_unknown_keys(mapping, ZSH_PLUGIN_ZINIT_ALLOWED_KEYS, where)
    _optional_bool(mapping.get("lucid"), f"{where}.lucid")
    _optional_bool(mapping.get("blockf"), f"{where}.blockf")
    _optional_bool(mapping.get("compile"), f"{where}.compile")
    _optional_string(mapping.get("atinit"), f"{where}.atinit")
    _optional_string(mapping.get("atload"), f"{where}.atload")
    _optional_string(mapping.get("from"), f"{where}.from")
    _optional_int(mapping.get("wait"), f"{where}.wait")
    _optional_int(mapping.get("depth"), f"{where}.depth")
    if mapping.get("ice") is not None:
        _string_list(mapping.get("ice"), f"{where}.ice")


@_schema_document
def validate_zsh_plugins_config(data: MappingLike, path: Path) -> MappingLike:
    _reject_unknown_keys(data, ZSH_TOP_LEVEL_KEYS, str(path))
    mode = data.get("mode")
    if not isinstance(mode, str) or mode not in {"groups", "individual"}:
        raise ValueError(f"{path}:mode must be 'groups' or 'individual'")
    default_group = data.get("default_group")
    if not isinstance(default_group, str) or not default_group.strip():
        raise ValueError(f"{path}:default_group must be a non-empty string")
    groups = _optional_mapping(data.get("groups"), f"{path}:groups")
    # Historical manifests commonly use the implicit fallback name ``misc``
    # without materializing that group until the first add. Preserve that
    # compatibility, but reject stale explicit default-group references.
    if default_group not in groups and default_group != "misc":
        raise ValueError(f"{path}:default_group must reference an existing group")
    seen_plugins: dict[str, str] = {}
    for group_name, group_value in groups.items():
        validate_name_component(group_name, f"{path}:groups key")
        group_mapping = _mapping(group_value, f"{path}:groups.{group_name}")
        _reject_unknown_keys(
            group_mapping, ZSH_GROUP_ALLOWED_KEYS, f"{path}:groups.{group_name}"
        )
        _optional_bool(
            group_mapping.get("enabled"), f"{path}:groups.{group_name}.enabled"
        )
        _optional_string(
            group_mapping.get("description"), f"{path}:groups.{group_name}.description"
        )
        _optional_phase(group_mapping.get("phase"), f"{path}:groups.{group_name}.phase")
        if "order" not in group_mapping:
            raise ValueError(f"{path}:groups.{group_name}.order is required")
        _optional_int(group_mapping.get("order"), f"{path}:groups.{group_name}.order")
        _validate_host_list(
            group_mapping.get("only_hosts"), f"{path}:groups.{group_name}.only_hosts"
        )
        _validate_host_list(
            group_mapping.get("exclude_hosts"),
            f"{path}:groups.{group_name}.exclude_hosts",
        )
        _validate_context_list(
            group_mapping.get("contexts"), f"{path}:groups.{group_name}.contexts"
        )
        _validate_context_list(
            group_mapping.get("exclude_contexts"),
            f"{path}:groups.{group_name}.exclude_contexts",
        )
        plugins = group_mapping.get("plugins")
        if plugins is None:
            continue
        _require_document_type(
            isinstance(plugins, Sequence) and not isinstance(plugins, (str, bytes)),
            f"{path}:groups.{group_name}.plugins must be a list",
        )
        for index, plugin_value in enumerate(plugins):
            plugin_mapping = _mapping(
                plugin_value, f"{path}:groups.{group_name}.plugins[{index}]"
            )
            _reject_unknown_keys(
                plugin_mapping,
                ZSH_PLUGIN_ALLOWED_KEYS,
                f"{path}:groups.{group_name}.plugins[{index}]",
            )
            plugin_name = plugin_mapping.get("plugin")
            plugin_name = validate_plugin_id(
                plugin_name, f"{path}:groups.{group_name}.plugins[{index}].plugin"
            )
            if plugin_name in seen_plugins:
                raise ValueError(
                    f"{path}: duplicate plugin {plugin_name!r} in groups "
                    f"{seen_plugins[plugin_name]!r} and {group_name!r}"
                )
            seen_plugins[plugin_name] = str(group_name)
            _optional_bool(
                plugin_mapping.get("enabled"),
                f"{path}:groups.{group_name}.plugins[{index}].enabled",
            )
            if "order" not in plugin_mapping:
                raise ValueError(
                    f"{path}:groups.{group_name}.plugins[{index}].order is required"
                )
            _optional_int(
                plugin_mapping.get("order"),
                f"{path}:groups.{group_name}.plugins[{index}].order",
            )
            _validate_host_list(
                plugin_mapping.get("only_hosts"),
                f"{path}:groups.{group_name}.plugins[{index}].only_hosts",
            )
            _validate_host_list(
                plugin_mapping.get("exclude_hosts"),
                f"{path}:groups.{group_name}.plugins[{index}].exclude_hosts",
            )
            _validate_context_list(
                plugin_mapping.get("contexts"),
                f"{path}:groups.{group_name}.plugins[{index}].contexts",
            )
            _validate_context_list(
                plugin_mapping.get("exclude_contexts"),
                f"{path}:groups.{group_name}.plugins[{index}].exclude_contexts",
            )
            _optional_phase(
                plugin_mapping.get("phase"),
                f"{path}:groups.{group_name}.plugins[{index}].phase",
            )
            detect_mapping = plugin_mapping.get("detect")
            if detect_mapping is not None:
                detect = _mapping(
                    detect_mapping,
                    f"{path}:groups.{group_name}.plugins[{index}].detect",
                )
                _reject_unknown_keys(
                    detect,
                    ZSH_PLUGIN_DETECT_KEYS,
                    f"{path}:groups.{group_name}.plugins[{index}].detect",
                )
                _optional_string(
                    detect.get("command"),
                    f"{path}:groups.{group_name}.plugins[{index}].detect.command",
                )
                _string_list(
                    detect.get("files"),
                    f"{path}:groups.{group_name}.plugins[{index}].detect.files",
                )
                env = detect.get("env")
                if env is not None:
                    env_mapping = _mapping(
                        env, f"{path}:groups.{group_name}.plugins[{index}].detect.env"
                    )
                    for env_key, env_value in env_mapping.items():
                        validate_shell_variable(
                            env_key,
                            f"{path}:groups.{group_name}.plugins[{index}].detect.env key",
                        )
                        _optional_string(
                            env_value,
                            f"{path}:groups.{group_name}.plugins[{index}].detect.env.{env_key}",
                        )
            zinit_mapping = plugin_mapping.get("zinit")
            if zinit_mapping is not None:
                _validate_zinit_mapping(
                    zinit_mapping, f"{path}:groups.{group_name}.plugins[{index}].zinit"
                )
            ice = plugin_mapping.get("ice")
            if ice is not None:
                _string_list(ice, f"{path}:groups.{group_name}.plugins[{index}].ice")
            source_files = plugin_mapping.get("source_files")
            if source_files is not None:
                _string_list(
                    source_files,
                    f"{path}:groups.{group_name}.plugins[{index}].source_files",
                )
    return data


@_schema_document
def validate_tools_config(data: MappingLike, path: Path) -> MappingLike:
    _reject_unknown_keys(data, TOOLS_TOP_LEVEL_KEYS, str(path))
    tools = _optional_mapping(data.get("tools"), f"{path}:tools")
    for tool_name, tool_value in tools.items():
        if not isinstance(tool_name, str) or not tool_name.strip():
            raise ValueError(f"{path}:tools keys must be non-empty strings")
        validate_tool_id(tool_name, f"{path}:tools key")
        tool = _mapping(tool_value, f"{path}:tools.{tool_name}")
        _reject_unknown_keys(tool, TOOLS_ENTRY_KEYS, f"{path}:tools.{tool_name}")
        _optional_bool(tool.get("enabled"), f"{path}:tools.{tool_name}.enabled")
        _optional_string(
            tool.get("description"), f"{path}:tools.{tool_name}.description"
        )
        _validate_host_list(
            tool.get("only_hosts"), f"{path}:tools.{tool_name}.only_hosts"
        )
        _validate_host_list(
            tool.get("exclude_hosts"), f"{path}:tools.{tool_name}.exclude_hosts"
        )
        _validate_context_list(
            tool.get("contexts"), f"{path}:tools.{tool_name}.contexts"
        )
        _validate_context_list(
            tool.get("exclude_contexts"), f"{path}:tools.{tool_name}.exclude_contexts"
        )
        _optional_phase(tool.get("phase"), f"{path}:tools.{tool_name}.phase")
        _optional_int(tool.get("order"), f"{path}:tools.{tool_name}.order")
        _optional_string(tool.get("binary_url"), f"{path}:tools.{tool_name}.binary_url")
        _optional_string(tool.get("script_url"), f"{path}:tools.{tool_name}.script_url")

        detect = tool.get("detect")
        if detect is not None:
            detect_mapping = _mapping(detect, f"{path}:tools.{tool_name}.detect")
            _reject_unknown_keys(
                detect_mapping, TOOLS_DETECT_KEYS, f"{path}:tools.{tool_name}.detect"
            )
            _optional_string(
                detect_mapping.get("command"),
                f"{path}:tools.{tool_name}.detect.command",
            )
            _string_list(
                detect_mapping.get("files"), f"{path}:tools.{tool_name}.detect.files"
            )

        for command_key in ("install", "uninstall", "update"):
            command_value = tool.get(command_key)
            if command_value is None:
                continue
            command_mapping = _mapping(
                command_value, f"{path}:tools.{tool_name}.{command_key}"
            )
            _reject_unknown_keys(
                command_mapping,
                TOOLS_COMMAND_KEYS,
                f"{path}:tools.{tool_name}.{command_key}",
            )
            _optional_string(
                command_mapping.get("command"),
                f"{path}:tools.{tool_name}.{command_key}.command",
            )

        init = tool.get("init")
        if init is not None:
            init_mapping = _mapping(init, f"{path}:tools.{tool_name}.init")
            _reject_unknown_keys(
                init_mapping, TOOLS_INIT_KEYS, f"{path}:tools.{tool_name}.init"
            )
            mode = init_mapping.get("mode")
            if not isinstance(mode, str) or mode not in TOOLS_INIT_MODES:
                raise ValueError(
                    f"{path}:tools.{tool_name}.init.mode must be one of: {', '.join(sorted(TOOLS_INIT_MODES))}"
                )
            _optional_string(
                init_mapping.get("command"), f"{path}:tools.{tool_name}.init.command"
            )
            _string_list(
                init_mapping.get("args"), f"{path}:tools.{tool_name}.init.args"
            )
            _optional_string(
                init_mapping.get("file"), f"{path}:tools.{tool_name}.init.file"
            )
            exports = init_mapping.get("exports")
            if exports is not None:
                exports_mapping = _mapping(
                    exports, f"{path}:tools.{tool_name}.init.exports"
                )
                for key, value in exports_mapping.items():
                    validate_shell_variable(
                        key, f"{path}:tools.{tool_name}.init.exports key"
                    )
                    _require_document_type(
                        isinstance(value, str),
                        f"{path}:tools.{tool_name}.init.exports must be a string mapping",
                    )
            _optional_bool(
                init_mapping.get("use_smartcache"),
                f"{path}:tools.{tool_name}.init.use_smartcache",
            )
            _optional_string(
                init_mapping.get("raw"), f"{path}:tools.{tool_name}.init.raw"
            )
    return data


@_schema_document
def validate_binaries_config(data: MappingLike, path: Path) -> MappingLike:
    _reject_unknown_keys(data, BINARIES_TOP_LEVEL_KEYS, str(path))
    binaries = _optional_mapping(data.get("binaries"), f"{path}:binaries")
    for binary_name, binary_value in binaries.items():
        validate_name_component(binary_name, f"{path}:binaries key")
        binary = _mapping(binary_value, f"{path}:binaries.{binary_name}")
        _reject_unknown_keys(
            binary, BINARIES_ENTRY_KEYS, f"{path}:binaries.{binary_name}"
        )
        asset_kind = binary.get("asset_kind", "binary")
        if (
            not isinstance(asset_kind, str)
            or asset_kind not in BINARIES_ASSET_KIND_VALUES
        ):
            raise ValueError(
                f"{path}:binaries.{binary_name}.asset_kind must be one of: {', '.join(sorted(BINARIES_ASSET_KIND_VALUES))}"
            )
        _optional_bool(binary.get("enabled"), f"{path}:binaries.{binary_name}.enabled")
        scope = binary.get("scope")
        if not isinstance(scope, str) or scope not in BINARIES_SCOPE_VALUES:
            raise ValueError(
                f"{path}:binaries.{binary_name}.scope must be one of: {', '.join(sorted(BINARIES_SCOPE_VALUES))}"
            )
        _optional_string(binary.get("host"), f"{path}:binaries.{binary_name}.host")
        _optional_string(
            binary.get("disabled_reason"),
            f"{path}:binaries.{binary_name}.disabled_reason",
        )
        for capability_key in (
            "requires_commands",
            "optional_commands",
            "requires_python",
        ):
            if binary.get(capability_key) is not None:
                _string_list(
                    binary.get(capability_key),
                    f"{path}:binaries.{binary_name}.{capability_key}",
                )
        by_mode = binary.get("requires_commands_by_mode")
        if by_mode is not None:
            mode_mapping = _mapping(
                by_mode, f"{path}:binaries.{binary_name}.requires_commands_by_mode"
            )
            for mode_name, commands in mode_mapping.items():
                validate_name_component(
                    mode_name,
                    f"{path}:binaries.{binary_name}.requires_commands_by_mode key",
                )
                _string_list(
                    commands,
                    f"{path}:binaries.{binary_name}.requires_commands_by_mode.{mode_name}",
                )
        if scope == "host":
            validate_host_id(binary.get("host"), f"{path}:binaries.{binary_name}.host")
        if asset_kind == "binary":
            source_path = binary.get("source_path")
            safe_relative_path(
                source_path, f"{path}:binaries.{binary_name}.source_path"
            )
        else:
            if binary.get("source_path") is not None:
                safe_relative_path(
                    binary.get("source_path"),
                    f"{path}:binaries.{binary_name}.source_path",
                )
        if binary.get("target_name") is not None:
            validate_name_component(
                binary.get("target_name"), f"{path}:binaries.{binary_name}.target_name"
            )
        _optional_string(
            binary.get("description"), f"{path}:binaries.{binary_name}.description"
        )
        kind = binary.get("kind")
        if kind is not None and (
            not isinstance(kind, str) or kind not in BINARIES_KIND_VALUES
        ):
            raise ValueError(
                f"{path}:binaries.{binary_name}.kind must be one of: {', '.join(sorted(BINARIES_KIND_VALUES))}"
            )
        _optional_string(
            binary.get("language"), f"{path}:binaries.{binary_name}.language"
        )
        _optional_string(
            binary.get("interpreter"), f"{path}:binaries.{binary_name}.interpreter"
        )
        _string_list(binary.get("tags"), f"{path}:binaries.{binary_name}.tags")
        _string_list(binary.get("aliases"), f"{path}:binaries.{binary_name}.aliases")
        _optional_string(
            binary.get("completion_name"),
            f"{path}:binaries.{binary_name}.completion_name",
        )

        completion = binary.get("completion")
        if completion is not None:
            completion_mapping = _mapping(
                completion, f"{path}:binaries.{binary_name}.completion"
            )
            _reject_unknown_keys(
                completion_mapping,
                BINARIES_COMPLETION_KEYS,
                f"{path}:binaries.{binary_name}.completion",
            )
            _optional_bool(
                completion_mapping.get("enabled"),
                f"{path}:binaries.{binary_name}.completion.enabled",
            )
            if completion_mapping.get("path") is not None:
                safe_relative_path(
                    completion_mapping.get("path"),
                    f"{path}:binaries.{binary_name}.completion.path",
                )
            _optional_string(
                completion_mapping.get("kind"),
                f"{path}:binaries.{binary_name}.completion.kind",
            )
            _optional_string(
                completion_mapping.get("generated_by"),
                f"{path}:binaries.{binary_name}.completion.generated_by",
            )
        elif asset_kind == "completion_only":
            raise ValueError(
                f"{path}:binaries.{binary_name}.completion is required for completion_only entries"
            )

        for command_key in ("build", "update", "doctor"):
            command_value = binary.get(command_key)
            if command_value is None:
                continue
            command_mapping = _mapping(
                command_value, f"{path}:binaries.{binary_name}.{command_key}"
            )
            _reject_unknown_keys(
                command_mapping,
                BINARIES_COMMAND_KEYS,
                f"{path}:binaries.{binary_name}.{command_key}",
            )
            _optional_string(
                command_mapping.get("command"),
                f"{path}:binaries.{binary_name}.{command_key}.command",
            )

        backup = binary.get("backup")
        if backup is not None:
            backup_mapping = _mapping(backup, f"{path}:binaries.{binary_name}.backup")
            _reject_unknown_keys(
                backup_mapping,
                BINARIES_BACKUP_KEYS,
                f"{path}:binaries.{binary_name}.backup",
            )
            _optional_string(
                backup_mapping.get("local"),
                f"{path}:binaries.{binary_name}.backup.local",
            )
            _optional_string(
                backup_mapping.get("git_safety_ref"),
                f"{path}:binaries.{binary_name}.backup.git_safety_ref",
            )
    return data


@_schema_document
def validate_completions_config(data: MappingLike, path: Path) -> MappingLike:
    _reject_unknown_keys(data, COMPLETIONS_TOP_LEVEL_KEYS, str(path))
    completions = _optional_mapping(data.get("completions"), f"{path}:completions")
    for entry_name, entry_value in completions.items():
        validate_name_component(entry_name, f"{path}:completions key")
        entry = _mapping(entry_value, f"{path}:completions.{entry_name}")
        _reject_unknown_keys(
            entry, COMPLETIONS_ENTRY_KEYS, f"{path}:completions.{entry_name}"
        )
        _optional_bool(entry.get("enabled"), f"{path}:completions.{entry_name}.enabled")
        scope = entry.get("scope")
        if not isinstance(scope, str) or scope not in COMPLETIONS_SCOPE_VALUES:
            raise ValueError(
                f"{path}:completions.{entry_name}.scope must be one of: {', '.join(sorted(COMPLETIONS_SCOPE_VALUES))}"
            )
        _optional_string(entry.get("host"), f"{path}:completions.{entry_name}.host")
        if scope == "host":
            validate_host_id(entry.get("host"), f"{path}:completions.{entry_name}.host")
        target_name = entry.get("target_name")
        validate_name_component(
            target_name, f"{path}:completions.{entry_name}.target_name"
        )
        source_path = entry.get("source_path")
        safe_relative_path(source_path, f"{path}:completions.{entry_name}.source_path")
        kind = entry.get("kind")
        if not isinstance(kind, str) or kind not in COMPLETIONS_KIND_VALUES:
            raise ValueError(
                f"{path}:completions.{entry_name}.kind must be one of: {', '.join(sorted(COMPLETIONS_KIND_VALUES))}"
            )
        _optional_string(
            entry.get("description"), f"{path}:completions.{entry_name}.description"
        )
        _string_list(entry.get("tags"), f"{path}:completions.{entry_name}.tags")
        _string_list(entry.get("aliases"), f"{path}:completions.{entry_name}.aliases")
        _optional_string(
            entry.get("generated_by"), f"{path}:completions.{entry_name}.generated_by"
        )
        _optional_string(entry.get("binary"), f"{path}:completions.{entry_name}.binary")
        _validate_context_list(
            entry.get("contexts"), f"{path}:completions.{entry_name}.contexts"
        )
        _validate_context_list(
            entry.get("exclude_contexts"),
            f"{path}:completions.{entry_name}.exclude_contexts",
        )
    return data


def _validate_shell_asset_common(entry: MappingLike, where: str) -> None:
    _optional_bool(entry.get("enabled"), f"{where}.enabled")
    scope = entry.get("scope")
    if not isinstance(scope, str) or scope not in SHELL_ASSET_SCOPE_VALUES:
        raise ValueError(
            f"{where}.scope must be one of: {', '.join(sorted(SHELL_ASSET_SCOPE_VALUES))}"
        )
    _optional_string(entry.get("host"), f"{where}.host")
    if scope == "host":
        validate_host_id(entry.get("host"), f"{where}.host")
    for context in _string_list(entry.get("contexts"), f"{where}.contexts"):
        validate_context_id(context, f"{where}.contexts")
    for context in _string_list(
        entry.get("exclude_contexts"), f"{where}.exclude_contexts"
    ):
        validate_context_id(context, f"{where}.exclude_contexts")
    _optional_string(entry.get("description"), f"{where}.description")
    _string_list(entry.get("tags"), f"{where}.tags")
    _optional_int(entry.get("order"), f"{where}.order")


@_schema_document
def validate_aliases_config(data: MappingLike, path: Path) -> MappingLike:
    _reject_unknown_keys(data, ALIASES_TOP_LEVEL_KEYS, str(path))
    aliases = _optional_mapping(data.get("aliases"), f"{path}:aliases")
    for entry_name, entry_value in aliases.items():
        entry = _mapping(entry_value, f"{path}:aliases.{entry_name}")
        _reject_unknown_keys(entry, ALIASES_ENTRY_KEYS, f"{path}:aliases.{entry_name}")
        _validate_shell_asset_common(entry, f"{path}:aliases.{entry_name}")
        name = entry.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(
                f"{path}:aliases.{entry_name}.name must be a non-empty string"
            )
        value = entry.get("value")
        _require_document_type(
            isinstance(value, str),
            f"{path}:aliases.{entry_name}.value must be a string",
        )
    return data


@_schema_document
def validate_env_config(data: MappingLike, path: Path) -> MappingLike:
    _reject_unknown_keys(data, ENV_TOP_LEVEL_KEYS, str(path))
    entries = _optional_mapping(data.get("env"), f"{path}:env")
    secret_owners: dict[str, str] = {}
    for entry_name, entry_value in entries.items():
        entry = _mapping(entry_value, f"{path}:env.{entry_name}")
        _reject_unknown_keys(entry, ENV_ENTRY_KEYS, f"{path}:env.{entry_name}")
        _validate_shell_asset_common(entry, f"{path}:env.{entry_name}")
        name = entry.get("name")
        validate_shell_variable(name, f"{path}:env.{entry_name}.name")
        has_value = isinstance(entry.get("value"), str)
        has_secret_ref = (
            isinstance(entry.get("secret_ref"), str)
            and str(entry.get("secret_ref")).strip()
        )
        if has_value == bool(has_secret_ref):
            raise ValueError(
                f"{path}:env.{entry_name} must define exactly one of value or secret_ref"
            )
        if has_secret_ref:
            secret_ref = str(entry["secret_ref"]).strip()
            previous = secret_owners.get(secret_ref)
            if previous is not None and previous != str(entry_name):
                raise ValueError(
                    f"{path}:env secret_ref '{secret_ref}' is owned by both "
                    f"'{previous}' and '{entry_name}'"
                )
            secret_owners[secret_ref] = str(entry_name)
        _optional_bool(entry.get("export"), f"{path}:env.{entry_name}.export")
    return data


@_schema_document
def validate_functions_config(data: MappingLike, path: Path) -> MappingLike:
    _reject_unknown_keys(data, FUNCTIONS_TOP_LEVEL_KEYS, str(path))
    entries = _optional_mapping(data.get("functions"), f"{path}:functions")
    for entry_name, entry_value in entries.items():
        entry = _mapping(entry_value, f"{path}:functions.{entry_name}")
        _reject_unknown_keys(
            entry, FUNCTIONS_ENTRY_KEYS, f"{path}:functions.{entry_name}"
        )
        _validate_shell_asset_common(entry, f"{path}:functions.{entry_name}")
        name = entry.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(
                f"{path}:functions.{entry_name}.name must be a non-empty string"
            )
        body = entry.get("body")
        _require_document_type(
            isinstance(body, str),
            f"{path}:functions.{entry_name}.body must be a string",
        )
        style = entry.get("style")
        if style is not None and (
            not isinstance(style, str) or style not in FUNCTION_STYLE_VALUES
        ):
            raise ValueError(
                f"{path}:functions.{entry_name}.style must be one of: {', '.join(sorted(FUNCTION_STYLE_VALUES))}"
            )
        shell = entry.get("shell")
        if shell is not None and not isinstance(shell, str):
            raise ValueError(f"{path}:functions.{entry_name}.shell must be a string")
    return data


@_schema_document
def validate_env_secrets_config(data: MappingLike, path: Path) -> MappingLike:
    _reject_unknown_keys(data, ENV_SECRETS_TOP_LEVEL_KEYS, str(path))
    secrets = _optional_mapping(data.get("secrets"), f"{path}:secrets")
    for key, value in secrets.items():
        if not isinstance(key, str) or not key.strip():
            raise ValueError(f"{path}:secrets keys must be non-empty strings")
        _require_document_type(
            isinstance(value, str), f"{path}:secrets.{key} must be a string"
        )
    return data


@_schema_document
def validate_warnings_config(data: MappingLike, path: Path) -> MappingLike:
    _reject_unknown_keys(data, WARNINGS_TOP_LEVEL_KEYS, str(path))
    warnings = _optional_mapping(data.get("warnings"), f"{path}:warnings")
    default_level = warnings.get("default")
    if default_level is not None and (
        not isinstance(default_level, str) or default_level not in WARNINGS_LEVEL_VALUES
    ):
        raise ValueError(
            f"{path}:warnings.default must be one of: {', '.join(sorted(WARNINGS_LEVEL_VALUES))}"
        )
    for source_name, source_rules in warnings.items():
        if source_name == "default":
            continue
        rules = _mapping(source_rules, f"{path}:warnings.{source_name}")
        for code, level in rules.items():
            if not isinstance(code, str) or not code.strip():
                raise ValueError(
                    f"{path}:warnings.{source_name} keys must be non-empty strings"
                )
            if not isinstance(level, str) or level not in WARNINGS_LEVEL_VALUES:
                raise ValueError(
                    f"{path}:warnings.{source_name}.{code} must be one of: {', '.join(sorted(WARNINGS_LEVEL_VALUES))}"
                )
    return data


CAPABILITIES_TOP_LEVEL_KEYS = {"schema_version", "policy", "python_packages", "assets"}
CAPABILITIES_ENTRY_KEYS = {
    "commands",
    "optional_commands",
    "python_modules",
    "commands_by_mode",
    "hosts",
    "platforms",
    "scope",
}
CAPABILITIES_POLICY = {
    "capability_failure": "fail-before-mutation",
    "unknown_platform": "do-not-auto-activate",
}


def _capability_names(value: Any, where: str) -> list[str]:
    # Historical inventories admit a single command/module as shorthand.
    values = [value] if isinstance(value, str) else _string_list(value, where)
    if any(
        not item.strip() or any(ch.isspace() or ord(ch) < 32 for ch in item)
        for item in values
    ):
        raise ValueError(f"{where} must contain nonempty names without whitespace")
    return values


@_schema_document
def validate_capabilities_config(data: MappingLike, path: Path) -> MappingLike:
    _reject_unknown_keys(data, CAPABILITIES_TOP_LEVEL_KEYS, str(path))
    version = data.get("schema_version", 1)
    if type(version) is not int or version != 1:
        raise ValueError(f"{path}: unsupported capability schema version")
    policy = _optional_mapping(data.get("policy"), f"{path}:policy")
    _reject_unknown_keys(policy, set(CAPABILITIES_POLICY), f"{path}:policy")
    for key, value in policy.items():
        if value != CAPABILITIES_POLICY[key]:
            raise ValueError(f"{path}:policy.{key} unsupported policy")
    packages = _optional_mapping(data.get("python_packages"), f"{path}:python_packages")
    for key, value in packages.items():
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{path}:python_packages values must be nonempty strings")
    assets = _mapping(data.get("assets", {}), f"{path}:assets")
    for name, raw in assets.items():
        validate_name_component(name, f"{path}:assets key")
        where = f"{path}:assets.{name}"
        entry = _mapping(raw, where)
        _reject_unknown_keys(entry, CAPABILITIES_ENTRY_KEYS, where)
        for field in ("commands", "optional_commands", "python_modules", "platforms"):
            _capability_names(entry.get(field), f"{where}.{field}")
        for host in _capability_names(entry.get("hosts"), f"{where}.hosts"):
            validate_host_id(host, f"{where}.hosts")
        scope = entry.get("scope")
        if scope is not None and (
            not isinstance(scope, str) or scope not in {"common", "host"}
        ):
            raise ValueError(f"{where}.scope must be common or host")
        modes = _optional_mapping(
            entry.get("commands_by_mode"), f"{where}.commands_by_mode"
        )
        for mode, commands in modes.items():
            validate_name_component(mode, f"{where}.commands_by_mode key")
            _capability_names(commands, f"{where}.commands_by_mode.{mode}")
    return data
