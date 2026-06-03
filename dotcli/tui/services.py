"""TUI-facing service adapters."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dotcli.host_resolution import get_host
from dotcli.paths import DOTFILES_DIR, config_file, hosts_file, legacy_config_files, legacy_hosts_files
from dotcli.services import binaries as binaries_service
from dotcli.services import completions as completions_service
from dotcli.services import git as git_service
from dotcli.services import rsync as rsync_service
from dotcli.services import shell_assets as shell_assets_service
from dotcli.services import zsh as zsh_service
from dotcli.services.dotclirc import dotclirc_dir, load_dotclirc
from dotcli.services.hosts import load_hosts_manifest
from dotcli.services.symlinks import (
    apply_symlink_plan,
    load_symlink_config,
    plan_symlinks,
    resolve_target_hosts,
)

try:
    from mikomn_tui.base.models import StatusCardData
except Exception:  # pragma: no cover - optional dependency
    StatusCardData = None  # type: ignore[assignment]


@dataclass(frozen=True)
class HostsPageState:
    current_host: str
    known_hosts: list[str]
    rows: list[dict[str, str]]


@dataclass(frozen=True)
class ConfigFragmentsPageState:
    current_host: str
    common_fragment: str
    host_fragments: list[str]


@dataclass(frozen=True)
class SymlinkPageState:
    current_host: str
    selected_hosts: list[str]
    total_links: int
    summary: str
    preview: list[dict[str, str]]


@dataclass(frozen=True)
class SymlinkMutationResult:
    selected_hosts: list[str]
    total_links: int
    created: int
    skipped: int
    errors: int
    dry_run: bool


@dataclass(frozen=True)
class BinariesPageState:
    total: int
    enabled: int
    rows: list[dict[str, str]]
    tags: list[str]


@dataclass(frozen=True)
class CompletionsPageState:
    total: int
    enabled: int
    rows: list[dict[str, str]]
    names: list[str]


@dataclass(frozen=True)
class DiagnosticsPageState:
    messages: list[str]



@dataclass(frozen=True)
class ShellAssetsPageState:
    current_host: str
    context: str
    aliases: list[dict[str, str]]
    env: list[dict[str, str]]
    functions: list[dict[str, str]]
    diagnostics: list[str]


@dataclass(frozen=True)
class ZshPageState:
    current_host: str
    context: str
    sources: list[dict[str, str]]
    files: list[str]
    diagnostics: list[str]


@dataclass(frozen=True)
class OperationsPageState:
    current_host: str
    rsync_available: bool
    git_available: bool
    recent_actions: list[str]


@dataclass(frozen=True)
class ToolsPageState:
    current_host: str
    context: str
    rows: list[dict[str, str]]
    diagnostics: list[dict[str, Any]]


@dataclass(frozen=True)
class OperationResult:
    action: str
    host: str
    summary: str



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


def resolve_tui_runtime(host: str | None = None, context: str | None = None) -> dict[str, str]:
    resolved_host = host or os.environ.get("DOTCLI_PARENT_HOST") or get_host()
    resolved_context = context or os.environ.get("DOTCLI_SHELL_CONTEXT") or "default"
    return {"host": resolved_host, "context": resolved_context}


def load_hosts_state(host: str | None = None) -> HostsPageState:
    current_host = host or get_host()
    _, hosts_data = load_hosts_manifest(Path(hosts_file()), legacy_hosts_files())
    rows = [
        {
            "host": name,
            "user": str(metadata.get("user", "")),
            "ip": str(metadata.get("ip", "")),
            "enabled": "yes" if metadata.get("enabled", True) else "no",
        }
        for name, metadata in sorted(hosts_data.items())
    ]
    return HostsPageState(
        current_host=current_host,
        known_hosts=[row["host"] for row in rows],
        rows=rows,
    )


def load_config_fragments_state(host: str | None = None) -> ConfigFragmentsPageState:
    current_host = host or get_host()
    config_path = Path(config_file())
    load_dotclirc(config_path, legacy_config_files())
    fragments_root = dotclirc_dir(config_path)
    common_fragment = str(fragments_root / "common.yaml")
    hosts_root = fragments_root / "hosts"
    host_fragments = sorted(path.name for path in hosts_root.glob("*.yaml")) if hosts_root.exists() else []
    return ConfigFragmentsPageState(
        current_host=current_host,
        common_fragment=common_fragment,
        host_fragments=host_fragments,
    )


def _symlink_preview(plan: dict[str, list[Any]], limit: int = 8) -> list[dict[str, str]]:
    preview: list[dict[str, str]] = []
    for host_name in sorted(plan):
        for spec in plan[host_name]:
            preview.append(
                {
                    "host": host_name,
                    "source": str(spec.source),
                    "target": str(spec.target),
                }
            )
            if len(preview) >= limit:
                return preview
    return preview


def plan_tui_symlinks(
    *,
    host: str | None = None,
    selected_host: str | None = None,
    all_hosts: bool = False,
    home_dir: Path | None = None,
    dotfiles_dir: Path | None = None,
) -> tuple[SymlinkPageState, dict[str, list[Any]]]:
    current_host = host or get_host()
    config_path = Path(config_file())
    config = load_symlink_config(config_path, legacy_config_files())
    target_hosts = resolve_target_hosts(
        config,
        host=selected_host,
        all_hosts=all_hosts,
        hosts=None,
        current_host=current_host,
    )
    plan = plan_symlinks(
        config,
        target_hosts=target_hosts,
        dotfiles_dir=dotfiles_dir or DOTFILES_DIR,
        home_dir=home_dir or Path.home(),
    )
    total_links = sum(len(items) for items in plan.values())
    page_state = SymlinkPageState(
        current_host=current_host,
        selected_hosts=target_hosts,
        total_links=total_links,
        summary=f"{len(target_hosts)} host(s), {total_links} planned symlink(s)",
        preview=_symlink_preview(plan),
    )
    return page_state, plan


def apply_tui_symlink_plan(
    plan: dict[str, list[Any]],
    *,
    tracking_base: Path | None = None,
    dry_run: bool = False,
    force: bool = False,
) -> SymlinkMutationResult:
    result = apply_symlink_plan(
        plan,
        tracking_base=tracking_base or (DOTFILES_DIR / ".state"),
        dry_run=dry_run,
        force=force,
    )
    selected_hosts = sorted(list(plan.keys()))
    total_links = sum(len(items) for items in plan.values())
    return SymlinkMutationResult(
        selected_hosts=selected_hosts,
        total_links=total_links,
        created=len(result.get("created", [])),
        skipped=len(result.get("skipped", [])),
        errors=len(result.get("errors", [])),
        dry_run=dry_run,
    )


def _normalize_rows(rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [{str(key): str(value) for key, value in row.items()} for row in rows]


def load_binaries_state() -> BinariesPageState:
    rows = _normalize_rows(list(binaries_service.binary_rows()))
    enabled = sum(1 for row in rows if row.get("enabled", "").lower() in {"true", "yes", "1"})
    return BinariesPageState(
        total=len(rows),
        enabled=enabled,
        rows=rows,
        tags=sorted(str(tag) for tag in binaries_service.binary_tags()),
    )


def load_completions_state() -> CompletionsPageState:
    rows = _normalize_rows(list(completions_service.completion_rows()))
    enabled = sum(1 for row in rows if row.get("enabled", "").lower() in {"true", "yes", "1"})
    return CompletionsPageState(
        total=len(rows),
        enabled=enabled,
        rows=rows,
        names=sorted(str(name) for name in completions_service.completion_names()),
    )



def load_shell_assets_state(host: str | None = None, context: str | None = None) -> ShellAssetsPageState:
    runtime = resolve_tui_runtime(host, context)
    aliases = _stringify_rows(shell_assets_service.alias_rows(runtime["host"], runtime["context"]), keys=("name", "enabled", "scope"))
    env = _stringify_rows(shell_assets_service.env_rows(runtime["host"], runtime["context"]), keys=("name", "enabled", "scope"))
    functions = _stringify_rows(shell_assets_service.function_rows(runtime["host"], runtime["context"]), keys=("name", "enabled", "scope"))
    diagnostics = (
        _stringify_messages(shell_assets_service.alias_doctor(runtime["host"], runtime["context"]))
        + _stringify_messages(shell_assets_service.env_doctor(runtime["host"], runtime["context"]))
        + _stringify_messages(shell_assets_service.function_doctor(runtime["host"], runtime["context"]))
    )
    return ShellAssetsPageState(
        current_host=runtime["host"],
        context=runtime["context"],
        aliases=aliases,
        env=env,
        functions=functions,
        diagnostics=diagnostics,
    )


def set_tui_shell_asset_enabled(
    kind: str,
    key_or_name: str,
    enabled: bool,
    *,
    host: str | None = None,
    context: str | None = None,
) -> OperationResult:
    runtime = resolve_tui_runtime(host, context)
    shell_assets_service.set_shell_asset_enabled(kind, key_or_name, enabled)
    state = "enabled" if enabled else "disabled"
    return OperationResult(
        action=f"{kind}.set-enabled",
        host=runtime["host"],
        summary=f"{kind} {key_or_name} {state} for {runtime['host']}/{runtime['context']}",
    )


def load_zsh_state(host: str | None = None, context: str | None = None) -> ZshPageState:
    runtime = resolve_tui_runtime(host, context)
    sources = _stringify_rows(zsh_service.source_rows(runtime["host"], runtime["context"]), keys=("logical_name", "phase", "enabled"))
    files = _stringify_messages(zsh_service.zsh_files(runtime["host"], runtime["context"]))
    diagnostics = _stringify_messages(zsh_service.zsh_doctor(runtime["host"], runtime["context"])) + _stringify_messages(
        zsh_service.startup_doctor(runtime["host"], runtime["context"])
    )
    return ZshPageState(
        current_host=runtime["host"],
        context=runtime["context"],
        sources=sources,
        files=files,
        diagnostics=diagnostics,
    )


def set_tui_zsh_mode(mode: str, *, host: str | None = None, context: str | None = None) -> OperationResult:
    runtime = resolve_tui_runtime(host, context)
    zsh_service.set_mode(mode)
    return OperationResult(action="zsh.set-mode", host=runtime["host"], summary=f"zsh mode set to {mode}")


def set_tui_plugin_enabled(
    plugin_name: str,
    enabled: bool,
    *,
    host: str | None = None,
    context: str | None = None,
) -> OperationResult:
    runtime = resolve_tui_runtime(host, context)
    zsh_service.set_plugin_enabled(plugin_name, enabled)
    state = "enabled" if enabled else "disabled"
    return OperationResult(action="zsh.plugin-enabled", host=runtime["host"], summary=f"plugin {plugin_name} {state}")


def normalize_tui_zsh_sources(
    *,
    write_filename_prefixes: bool = False,
    host: str | None = None,
    context: str | None = None,
) -> OperationResult:
    runtime = resolve_tui_runtime(host, context)
    changes = zsh_service.normalize_sources(write_filename_prefixes=write_filename_prefixes)
    return OperationResult(
        action="zsh.normalize-sources",
        host=runtime["host"],
        summary=f"normalized {len(changes)} zsh source entries",
    )


def load_diagnostics_state(host: str | None = None, context: str | None = None) -> DiagnosticsPageState:
    runtime = resolve_tui_runtime(host, context)
    messages: list[str] = []
    for issue in zsh_service.zsh_doctor(runtime["host"], runtime["context"]):
        messages.append(str(issue))
    for issue in binaries_service.binary_doctor():
        messages.append(str(issue))
    for issue in completions_service.completion_doctor():
        messages.append(str(issue))
    if not messages:
        messages.append("No diagnostics reported by shared services.")
    return DiagnosticsPageState(messages=messages)





def load_operations_state(host: str | None = None) -> OperationsPageState:
    runtime = resolve_tui_runtime(host, None)
    return OperationsPageState(
        current_host=runtime["host"],
        rsync_available=True,
        git_available=True,
        recent_actions=[],
    )


def load_tools_state(host: str | None = None, context: str | None = None) -> ToolsPageState:
    runtime = resolve_tui_runtime(host, context)
    rows = _normalize_rows(list(zsh_service.tool_rows(runtime["host"], runtime["context"])))
    diagnostics = list(zsh_service.tool_doctor(None, runtime["host"], runtime["context"]))
    return ToolsPageState(
        current_host=runtime["host"],
        context=runtime["context"],
        rows=rows,
        diagnostics=diagnostics,
    )


def run_tui_rsync_sync(host: str, *, dry_run: bool = False, verbose: bool = False) -> OperationResult:
    rsync_service.rsync_sync(host, dry_run=dry_run, verbose=verbose)
    mode = "dry-run " if dry_run else ""
    return OperationResult(action="rsync.sync", host=host, summary=f"{mode}sync completed for {host}".strip())


def run_tui_rsync_exec(
    host: str,
    command: list[str] | tuple[str, ...] | str,
    *,
    dry_run: bool = False,
    verbose: bool = False,
) -> OperationResult:
    rsync_service.rsync_exec(host, command, dry_run=dry_run, verbose=verbose)
    rendered = command if isinstance(command, str) else " ".join(str(part) for part in command)
    mode = "dry-run " if dry_run else ""
    return OperationResult(action="rsync.exec", host=host, summary=f"{mode}exec `{rendered}` on {host}".strip())


def run_tui_git_action(
    action: str,
    *,
    dry_run: bool = False,
    verbose: bool = False,
    auto_add: bool = False,
) -> OperationResult:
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
    return OperationResult(action=f"git.{normalized}", host="-", summary=f"git {normalized} completed")


def load_dashboard_state(host: str | None = None, context: str | None = None) -> dict[str, Any]:
    runtime = resolve_tui_runtime(host, context)
    hosts_state = load_hosts_state(runtime["host"])
    config_state = load_config_fragments_state(runtime["host"])
    symlink_state, _ = plan_tui_symlinks(host=runtime["host"])
    binaries_state = load_binaries_state()
    completions_state = load_completions_state()
    diagnostics_state = load_diagnostics_state(runtime["host"], runtime["context"])
    shell_assets_state = load_shell_assets_state(runtime["host"], runtime["context"])
    zsh_state = load_zsh_state(runtime["host"], runtime["context"])
    operations_state = load_operations_state(runtime["host"])
    tools_state = load_tools_state(runtime["host"], runtime["context"])
    recent_actions = list(operations_state.recent_actions)
    return {
        "host": runtime["host"],
        "context": runtime["context"],
        "screens": [
            "dashboard",
            "hosts",
            "config fragments",
            "tools",
            "symlinks",
            "binaries",
            "completions",
            "shell assets",
            "zsh/plugin management",
            "rsync/git actions",
            "diagnostics",
        ],
        "known_hosts": hosts_state.known_hosts,
        "config_fragment_count": 1 + len(config_state.host_fragments),
        "symlink_summary": symlink_state.summary,
        "diagnostics": list(diagnostics_state.messages),
        "recent_actions": recent_actions,
        "shell_assets_summary": str(len(shell_assets_state.aliases) + len(shell_assets_state.env) + len(shell_assets_state.functions)),
        "zsh_summary": str(len(zsh_state.sources)),
        "tools_summary": str(len(tools_state.rows)),
        "hosts_state": hosts_state,
        "config_state": config_state,
        "symlink_state": symlink_state,
        "binaries_state": binaries_state,
        "completions_state": completions_state,
        "diagnostics_state": diagnostics_state,
        "shell_assets_state": shell_assets_state,
        "zsh_state": zsh_state,
        "operations_state": operations_state,
        "tools_state": tools_state,
    }


def build_dashboard_cards(state: dict[str, Any]) -> list[Any]:
    cards = [
        {"id": "host", "title": "Host", "value": str(state.get("host", "unknown")), "status": "info"},
        {"id": "context", "title": "Context", "value": str(state.get("context", "default")), "status": "info"},
        {"id": "screens", "title": "Screens", "value": str(len(state.get("screens", []))), "status": "success"},
        {"id": "diag", "title": "Diagnostics", "value": str(len(state.get("diagnostics", []))), "status": "warning"},
        {"id": "recent", "title": "Recent Ops", "value": str(len(state.get("recent_actions", []))), "status": "info"},
    ]
    if StatusCardData is None:
        return cards
    return [StatusCardData(**card) for card in cards]
