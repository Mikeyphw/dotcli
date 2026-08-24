"""CLI-facing adapters that normalize shared asset service state."""

from __future__ import annotations

from typing import Any

from dotcli.services import binaries as binaries_service
from dotcli.services import completions as completions_service
from dotcli.services.diagnostics import findings_from_items, messages_from_findings
from dotcli.services import shell_assets as shell_assets_service
from dotcli.services import zsh as zsh_service


def _normalize_rows(rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [{str(key): str(value) for key, value in row.items()} for row in rows]


def _stringify_rows(rows: Any, *, keys: tuple[str, ...]) -> list[dict[str, str]]:
    normalized: list[dict[str, str]] = []
    for row in rows or []:
        if isinstance(row, dict):
            normalized.append({key: str(row.get(key, "")) for key in keys})
        else:
            normalized.append({keys[0]: str(row), **{key: "" for key in keys[1:]}})
    return normalized


def _stringify_messages(items: Any) -> list[str]:
    return [str(item) for item in (items or [])]


def load_cli_binaries_state() -> dict[str, Any]:
    rows = _normalize_rows(list(binaries_service.binary_rows()))
    enabled = sum(
        1 for row in rows if row.get("enabled", "").lower() in {"true", "yes", "1"}
    )
    return {
        "total": len(rows),
        "enabled": enabled,
        "rows": rows,
        "tags": sorted(str(tag) for tag in binaries_service.binary_tags()),
    }


def load_cli_completions_state() -> dict[str, Any]:
    rows = _normalize_rows(list(completions_service.completion_rows()))
    enabled = sum(
        1 for row in rows if row.get("enabled", "").lower() in {"true", "yes", "1"}
    )
    return {
        "total": len(rows),
        "enabled": enabled,
        "rows": rows,
        "names": sorted(str(name) for name in completions_service.completion_names()),
    }


def load_cli_shell_assets_state(host: str, context: str) -> dict[str, Any]:
    alias_findings = findings_from_items(
        "alias", shell_assets_service.alias_doctor(host, context)
    )
    env_findings = findings_from_items(
        "env", shell_assets_service.env_doctor(host, context)
    )
    function_findings = findings_from_items(
        "function", shell_assets_service.function_doctor(host, context)
    )
    return {
        "current_host": host,
        "context": context,
        "aliases": _stringify_rows(
            shell_assets_service.alias_rows(host, context),
            keys=("name", "enabled", "scope"),
        ),
        "env": _stringify_rows(
            shell_assets_service.env_rows(host, context),
            keys=("name", "enabled", "scope"),
        ),
        "functions": _stringify_rows(
            shell_assets_service.function_rows(host, context),
            keys=("name", "enabled", "scope"),
        ),
        "diagnostics": messages_from_findings(
            alias_findings + env_findings + function_findings
        ),
    }


from dotcli.services import git as git_service
from dotcli.services import rsync as rsync_service


def load_cli_zsh_state(host: str, context: str) -> dict[str, Any]:
    zsh_findings = findings_from_items("zsh", zsh_service.zsh_doctor(host, context))
    startup_findings = findings_from_items(
        "zsh", zsh_service.startup_doctor(host, context)
    )
    return {
        "current_host": host,
        "context": context,
        "sources": _stringify_rows(
            zsh_service.source_rows(host, context),
            keys=("logical_name", "phase", "enabled"),
        ),
        "files": _stringify_messages(zsh_service.zsh_files(host, context)),
        "diagnostics": messages_from_findings(zsh_findings + startup_findings),
    }


def load_cli_operations_state(host: str) -> dict[str, Any]:
    return {
        "current_host": host,
        "rsync_available": True,
        "git_available": True,
        "recent_actions": [],
    }


def load_cli_tools_state(host: str, context: str) -> dict[str, Any]:
    rows = _normalize_rows(list(zsh_service.tool_rows(host, context)))
    diagnostics = messages_from_findings(
        findings_from_items("tool", zsh_service.tool_doctor(None, host, context))
    )
    return {
        "current_host": host,
        "context": context,
        "rows": rows,
        "diagnostics": diagnostics,
    }


def run_cli_rsync_sync(
    host: str, *, dry_run: bool = False, verbose: bool = False
) -> dict[str, str]:
    rsync_service.rsync_sync(host, dry_run=dry_run, verbose=verbose)
    mode = "dry-run " if dry_run else ""
    return {
        "action": "rsync.sync",
        "host": host,
        "summary": f"{mode}sync completed for {host}".strip(),
    }


def run_cli_rsync_exec(
    host: str,
    command: list[str] | tuple[str, ...] | str,
    *,
    dry_run: bool = False,
    verbose: bool = False,
) -> dict[str, str]:
    rsync_service.rsync_exec(host, command, dry_run=dry_run, verbose=verbose)
    rendered = (
        command if isinstance(command, str) else " ".join(str(part) for part in command)
    )
    mode = "dry-run " if dry_run else ""
    return {
        "action": "rsync.exec",
        "host": host,
        "summary": f"{mode}exec `{rendered}` on {host}".strip(),
    }


def run_cli_git_action(
    action: str,
    *,
    dry_run: bool = False,
    verbose: bool = False,
    auto_add: bool = False,
) -> dict[str, str]:
    normalized = str(action or "").strip().lower()
    if normalized == "push":
        git_service.git_push(dry_run=dry_run, verbose=verbose, auto_add=auto_add)
    elif normalized == "pull":
        git_service.git_pull(dry_run=dry_run, verbose=verbose)
    elif normalized == "status":
        git_service.git_status(dry_run=dry_run, verbose=verbose)
    elif normalized in {"resolve", "resolve-conflicts"}:
        git_service.resolve_conflicts(dry_run=dry_run, verbose=verbose)
        normalized = "resolve"
    else:
        raise ValueError(f"unsupported git action: {action}")
    return {
        "action": f"git.{normalized}",
        "host": "-",
        "summary": f"git {normalized} completed",
    }


from pathlib import Path

from dotcli.services.dotclirc import dotclirc_dir, load_dotclirc
from dotcli.paths import config_file, legacy_config_files


def load_cli_config_fragments_state(host: str) -> dict[str, Any]:
    config_path = Path(config_file())
    load_dotclirc(config_path, legacy_config_files())
    fragments_root = dotclirc_dir(config_path)
    hosts_root = fragments_root / "hosts"
    return {
        "current_host": host,
        "common_fragment": str(fragments_root / "common.yaml"),
        "host_fragments": (
            sorted(path.name for path in hosts_root.glob("*.yaml"))
            if hosts_root.exists()
            else []
        ),
    }


def load_cli_diagnostics_state(host: str, context: str) -> dict[str, Any]:
    messages = messages_from_findings(
        findings_from_items("zsh", zsh_service.zsh_doctor(host, context))
    )
    messages += messages_from_findings(
        findings_from_items("binary", binaries_service.binary_doctor())
    )
    messages += messages_from_findings(
        findings_from_items("completion", completions_service.completion_doctor())
    )
    if not messages:
        messages.append("No diagnostics reported by shared services.")
    return {"messages": messages}


def set_cli_shell_asset_enabled(
    kind: str, key_or_name: str, enabled: bool, *, host: str, context: str
) -> dict[str, str]:
    shell_assets_service.set_shell_asset_enabled(kind, key_or_name, enabled=enabled)
    state = "enabled" if enabled else "disabled"
    return {
        "action": f"{kind}.set-enabled",
        "host": host,
        "summary": f"{kind} {key_or_name} {state} for {host}/{context}",
    }


def set_cli_zsh_mode(mode: str, *, host: str, context: str) -> dict[str, str]:
    zsh_service.set_mode(mode)
    return {
        "action": "zsh.set-mode",
        "host": host,
        "summary": f"zsh mode set to {mode}",
    }


def set_cli_plugin_enabled(
    plugin_name: str, enabled: bool, *, host: str, context: str
) -> dict[str, str]:
    zsh_service.set_plugin_enabled(plugin_name, enabled)
    state = "enabled" if enabled else "disabled"
    return {
        "action": "zsh.plugin-enabled",
        "host": host,
        "summary": f"plugin {plugin_name} {state}",
    }


def normalize_cli_zsh_sources(
    *, write_filename_prefixes: bool = False, host: str, context: str
) -> dict[str, str]:
    changes = zsh_service.normalize_sources(
        write_filename_prefixes=write_filename_prefixes
    )
    return {
        "action": "zsh.normalize-sources",
        "host": host,
        "summary": f"normalized {len(changes)} zsh source entries",
    }
