from __future__ import annotations

import os
import subprocess
from typing import Any

from .config_io import load_validated_yaml_with_legacy_migration
from .config_validation import format_config_error, validate_hosts_config
from .paths import hosts_file, legacy_hosts_files


def normalize_host_name(value: str | None) -> str:
    text = (value or "").strip()
    if not text:
        return "unknown"
    return text.replace(".", "_").replace("-", "_")


def _hostname_command() -> str:
    try:
        result = subprocess.run(
            ["hostname"],
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.strip()


def _configured_host_names() -> set[str]:
    path = hosts_file()
    if not path.exists():
        return set()
    try:
        data = load_validated_yaml_with_legacy_migration(path, legacy_hosts_files(), validate_hosts_config)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        _ = format_config_error(exc, path)
        return set()
    if not isinstance(data, dict):
        return set()
    return {str(name) for name in data.keys()}


def host_detection_details() -> dict[str, Any]:
    configured_hosts = _configured_host_names()
    env_override_raw = os.environ.get("DOTCLI_HOST", "").strip()
    hostname_env_raw = os.environ.get("HOSTNAME", "").strip()
    hostname_cmd_raw = _hostname_command()

    env_override = normalize_host_name(env_override_raw)
    hostname_env = normalize_host_name(hostname_env_raw)
    hostname_cmd = normalize_host_name(hostname_cmd_raw)

    resolved = "unknown"
    reason = "no matching host detected"

    if env_override_raw:
        resolved = env_override
        reason = "DOTCLI_HOST"
    elif os.environ.get("TERMUX_VERSION"):
        resolved = "termux"
        reason = "TERMUX_VERSION"
    elif hostname_env != "unknown" and hostname_env in configured_hosts:
        resolved = hostname_env
        reason = "HOSTNAME"
    elif hostname_cmd != "unknown" and hostname_cmd in configured_hosts:
        resolved = hostname_cmd
        reason = "hostname command"

    return {
        "resolved_host": resolved,
        "reason": reason,
        "configured_hosts": sorted(configured_hosts),
        "env_override_raw": env_override_raw,
        "hostname_env_raw": hostname_env_raw,
        "hostname_cmd_raw": hostname_cmd_raw,
        "env_override_normalized": env_override,
        "hostname_env_normalized": hostname_env,
        "hostname_cmd_normalized": hostname_cmd,
        "termux_version": os.environ.get("TERMUX_VERSION", ""),
    }


def get_host() -> str:
    return str(host_detection_details()["resolved_host"])
