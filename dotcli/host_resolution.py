from __future__ import annotations

import subprocess
from typing import Any

from dotcli.runtime_context import current_runtime, runtime_env

from .cancellation import run_cancellable
from .invariants import (
    configured_host_names,
    enabled_host_names,
    host_match_key,
    resolve_configured_host,
    validate_host_id,
)
from .services.hosts import load_hosts_manifest


def normalize_host_name(value: str | None) -> str:
    """Compatibility normalization used for detection diagnostics only."""
    text = (value or "").strip()
    if not text:
        return "unknown"
    try:
        return host_match_key(text)
    except ValueError:
        return "unknown"


def _hostname_command() -> str:
    active = current_runtime()
    if active is not None:
        return active.hostname
    try:
        result = run_cancellable(
            ["hostname"], mutating=False, check=True, capture_output=True, text=True
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.strip()


def _configured_hosts() -> dict[str, dict[str, Any]]:
    _, data = load_hosts_manifest()
    return data


def _resolve_detected(raw: str, hosts: dict[str, dict[str, Any]]) -> str | None:
    if not raw.strip():
        return None
    try:
        return resolve_configured_host(raw.strip(), hosts, enabled_only=True)
    except ValueError:
        return None


def _resolve_explicit(raw: str, hosts: dict[str, dict[str, Any]]) -> str | None:
    if not raw.strip():
        return None
    try:
        requested = validate_host_id(raw.strip(), "DOTCLI_HOST")
    except ValueError:
        return None
    if not hosts:
        return requested
    return resolve_configured_host(requested, hosts, enabled_only=False)


def host_detection_details() -> dict[str, Any]:
    hosts = _configured_hosts()
    configured = configured_host_names(hosts) if hosts else []
    enabled = enabled_host_names(hosts) if hosts else []
    env_override_raw = runtime_env("DOTCLI_HOST", "").strip()
    hostname_env_raw = runtime_env("HOSTNAME", "").strip()
    hostname_cmd_raw = _hostname_command()

    env_override = normalize_host_name(env_override_raw)
    hostname_env = normalize_host_name(hostname_env_raw)
    hostname_cmd = normalize_host_name(hostname_cmd_raw)

    resolved = "unknown"
    reason = "no matching enabled host detected"

    explicit = _resolve_explicit(env_override_raw, hosts)
    env_match = _resolve_detected(hostname_env_raw, hosts)
    cmd_match = _resolve_detected(hostname_cmd_raw, hosts)
    termux_match = (
        _resolve_detected("termux", hosts)
        if hosts
        else ("termux" if runtime_env("TERMUX_VERSION") else None)
    )

    if env_override_raw and explicit:
        resolved = explicit
        reason = "DOTCLI_HOST"
    elif env_match:
        resolved = env_match
        reason = "HOSTNAME"
    elif cmd_match:
        resolved = cmd_match
        reason = "hostname command"
    elif runtime_env("TERMUX_VERSION") and termux_match:
        resolved = termux_match
        reason = "TERMUX_VERSION"
    elif env_override_raw:
        reason = "DOTCLI_HOST does not name a configured host"

    return {
        "resolved_host": resolved,
        "reason": reason,
        "configured_hosts": sorted(configured),
        "enabled_hosts": sorted(enabled),
        "env_override_raw": env_override_raw,
        "hostname_env_raw": hostname_env_raw,
        "hostname_cmd_raw": hostname_cmd_raw,
        "env_override_normalized": env_override,
        "hostname_env_normalized": hostname_env,
        "hostname_cmd_normalized": hostname_cmd,
        "termux_version": runtime_env("TERMUX_VERSION", ""),
    }


def get_host() -> str:
    return str(host_detection_details()["resolved_host"])
