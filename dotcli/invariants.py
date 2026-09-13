"""Shared validation and confinement invariants for Dotcli domain boundaries."""

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath
from typing import Any, Mapping

_HOST_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+@-]*$")
_CONTEXT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
_SHELL_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_PLUGIN_RE = re.compile(r"^[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+$")
_TOOL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.+@-]*$")

HOST_KIND_VALUES = {"workstation", "remote", "termux", "chroot"}
WAKE_METHOD_VALUES = {"none", "http_post", "send_command"}
_WAKE_METHOD_ALIASES = {
    "off": "none",
    "disabled": "none",
    "command": "send_command",
    "termux-command": "send_command",
    "wol": "http_post",
    "http": "http_post",
}
_LEGACY_KIND_BY_HOST = {
    "termux": "termux",
    "termux_root": "termux",
    "chroot": "chroot",
    "chroot_env": "chroot",
    "manjaro_chroot": "chroot",
}


def _require_string(value: Any, field: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string")
    text = value.strip()
    if not text:
        raise ValueError(f"{field} must be a non-empty string")
    return text


def validate_host_id(value: Any, field: str = "host") -> str:
    text = _require_string(value, field)
    if text in {".", ".."} or not _HOST_ID_RE.fullmatch(text):
        raise ValueError(f"{field} must be a safe host identifier")
    return text


def host_match_key(value: Any, field: str = "host") -> str:
    """Return the canonical key used only to match detected host spellings."""
    text = validate_host_id(value, field)
    return re.sub(r"[.-]+", "_", text).casefold()


def host_env_key(value: Any, field: str = "host") -> str:
    return host_match_key(value, field).upper()


def validate_host_identities(hosts: Mapping[Any, Any], field: str = "hosts") -> None:
    seen_match: dict[str, str] = {}
    seen_env: dict[str, str] = {}
    for raw_name in hosts.keys():
        name = validate_host_id(raw_name, f"{field} key")
        match_key = host_match_key(name)
        env_key = host_env_key(name)
        if match_key in seen_match and seen_match[match_key] != name:
            raise ValueError(
                f"{field} host identifiers {seen_match[match_key]!r} and {name!r} collide after normalization"
            )
        if env_key in seen_env and seen_env[env_key] != name:
            raise ValueError(
                f"{field} host identifiers {seen_env[env_key]!r} and {name!r} collide in generated environment keys"
            )
        seen_match[match_key] = name
        seen_env[env_key] = name


def configured_host_names(hosts: Mapping[str, Any]) -> list[str]:
    validate_host_identities(hosts)
    return [validate_host_id(name) for name in hosts.keys()]


def enabled_host_names(hosts: Mapping[str, Any]) -> list[str]:
    names = configured_host_names(hosts)
    return [
        name
        for name in names
        if isinstance(hosts.get(name), Mapping)
        and bool(hosts[name].get("enabled", True))
    ]


def resolve_configured_host(
    value: Any, hosts: Mapping[str, Any], *, enabled_only: bool = False
) -> str | None:
    text = validate_host_id(value)
    candidates = (
        enabled_host_names(hosts) if enabled_only else configured_host_names(hosts)
    )
    by_key = {host_match_key(name): name for name in candidates}
    return by_key.get(host_match_key(text))


def validate_port(
    value: Any, field: str = "port", *, optional: bool = False
) -> int | None:
    if value is None and optional:
        return None
    if not isinstance(value, int) or isinstance(
        value, bool
    ):  # bool is intentionally rejected.
        raise ValueError(f"{field} must be an integer")
    if not 1 <= value <= 65535:
        raise ValueError(f"{field} must be between 1 and 65535")
    return value


def validate_config_filename(value: Any, field: str = "config filename") -> str:
    """Validate a config file basename supplied through CLI/env boundaries."""
    text = validate_name_component(value, field)
    if "/" in text or "\\" in text:
        raise ValueError(f"{field} must be a file name, not a path")
    if text.startswith(".") and text not in {".dotignore.yaml"}:
        # Hidden config names are allowed only when they are a documented file.
        # Dotclirc itself is intentionally stored under dotfiles/bin/.
        raise ValueError(f"{field} must not be a hidden traversal-like name")
    if not text.endswith((".yaml", ".yml")):
        raise ValueError(f"{field} must end with .yaml or .yml")
    return text


def validate_host_kind(value: Any, field: str = "host kind") -> str:
    text = _require_string(value, field)
    if text not in HOST_KIND_VALUES:
        allowed = ", ".join(sorted(HOST_KIND_VALUES))
        raise ValueError(f"{field} must be one of: {allowed}")
    return text


def normalize_wake_method(value: Any, field: str = "wake method") -> str:
    text = _require_string(value, field)
    normalized = _WAKE_METHOD_ALIASES.get(text, text)
    if normalized not in WAKE_METHOD_VALUES:
        allowed = ", ".join(sorted(WAKE_METHOD_VALUES))
        raise ValueError(f"{field} must be one of: {allowed}")
    return normalized


def validate_wake_method(value: Any, field: str = "wake method") -> str:
    text = _require_string(value, field)
    if text not in WAKE_METHOD_VALUES:
        allowed = ", ".join(sorted(WAKE_METHOD_VALUES))
        raise ValueError(f"{field} must be one of: {allowed}")
    return text


def canonical_host_kind(
    host: Any | None = None, metadata: Mapping[Any, Any] | None = None
) -> str:
    """Return the canonical host kind used by scaffold and transport code.

    Persisted ``kind`` metadata is authoritative. Name-based fallbacks are kept
    only for legacy/in-memory callers that have not loaded hosts.yaml yet.
    """
    meta = metadata if isinstance(metadata, Mapping) else {}
    kind = meta.get("kind")
    if isinstance(kind, str) and kind.strip():
        return validate_host_kind(kind, "host kind")
    if meta.get("chroot_path"):
        return "chroot"
    if host is not None:
        host_name = validate_host_id(host, "host")
        legacy = _LEGACY_KIND_BY_HOST.get(host_name)
        if legacy:
            return legacy
    if meta.get("ssh_host") or meta.get("ip"):
        return "remote"
    return "workstation"


def safe_relative_path(value: Any, field: str = "path") -> Path:
    text = _require_string(value, field)
    if "\\" in text:
        raise ValueError(f"{field} must use repository-relative '/' separators")
    candidate = PurePosixPath(text)
    if candidate.is_absolute() or text.startswith("/"):
        raise ValueError(f"{field} must be repository-relative")
    if any(part in {"", ".", ".."} for part in candidate.parts):
        raise ValueError(f"{field} contains an unsafe path component")
    return Path(*candidate.parts)


def confined_path(root: Path, value: Any, field: str = "path") -> Path:
    relative = safe_relative_path(value, field)
    base = Path(root).resolve(strict=False)
    candidate = (base / relative).resolve(strict=False)
    try:
        candidate.relative_to(base)
    except ValueError as exc:
        raise ValueError(f"{field} resolves outside {base}") from exc
    return candidate


def validate_name_component(value: Any, field: str = "name") -> str:
    text = _require_string(value, field)
    if text in {".", ".."} or not _NAME_RE.fullmatch(text):
        raise ValueError(f"{field} must be a safe single path component")
    return text


def validate_context_id(value: Any, field: str = "context") -> str:
    text = _require_string(value, field)
    if text in {".", ".."} or not _CONTEXT_RE.fullmatch(text):
        raise ValueError(f"{field} must be a safe context identifier")
    return text


def context_key(value: Any, field: str = "context") -> str:
    """Return a reversible, filename-safe key for a validated shell context."""
    text = validate_context_id(value, field)
    return text.replace("-", "~2d").replace(".", "~2e").replace(":", "~3a")


def context_from_key(value: Any, field: str = "context key") -> str:
    """Decode a context key emitted by :func:`context_key`."""
    text = _require_string(value, field)
    decoded = text.replace("~3a", ":").replace("~2e", ".").replace("~2d", "-")
    if context_key(decoded) != text:
        raise ValueError(f"{field} is not a canonical context key")
    return decoded


def validate_shell_variable(value: Any, field: str = "environment variable") -> str:
    text = _require_string(value, field)
    if not _SHELL_NAME_RE.fullmatch(text):
        raise ValueError(f"{field} must be a valid shell variable name")
    return text


def validate_plugin_id(value: Any, field: str = "plugin") -> str:
    text = _require_string(value, field)
    if not _PLUGIN_RE.fullmatch(text):
        raise ValueError(f"{field} must be a safe owner/repository plugin identifier")
    return text


def validate_tool_id(value: Any, field: str = "tool") -> str:
    text = _require_string(value, field)
    if not _TOOL_RE.fullmatch(text):
        raise ValueError(f"{field} must be a safe tool identifier")
    return text
