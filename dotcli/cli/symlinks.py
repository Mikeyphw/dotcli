"""CLI symlink adapters backed by the shared service layer."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from rich.console import Console

from dotcli.cli.presenters import print_success, render_issue_list
from dotcli.host_resolution import get_host
from dotcli.paths import DOTFILES_DIR, config_file, legacy_config_files, tracking_dir
from dotcli.runtime_context import runtime_home, runtime_path
from dotcli.services.symlinks import (
    apply_symlink_plan,
    load_symlink_config,
    plan_symlinks,
    resolve_target_hosts,
)


def plan_cli_symlinks(
    *,
    host: str | None = None,
    all_hosts: bool = False,
    current_host: str | None = None,
    home_dir: Path | None = None,
    dotfiles_dir: Path | None = None,
) -> tuple[dict[str, Any], dict[str, list[Any]]]:
    """Build the canonical CLI symlink plan from shared services."""
    effective_host = current_host or get_host()
    config = load_symlink_config(Path(config_file()), legacy_config_files())
    target_hosts = resolve_target_hosts(
        config,
        host=host,
        all_hosts=all_hosts,
        hosts=None,
        current_host=effective_host,
    )
    plan = plan_symlinks(
        config,
        target_hosts=target_hosts,
        dotfiles_dir=dotfiles_dir or runtime_path("dotfiles", DOTFILES_DIR),
        home_dir=home_dir or runtime_home(),
    )
    total_links = sum(len(items) for items in plan.values())
    return (
        {
            "current_host": effective_host,
            "selected_hosts": target_hosts,
            "total_links": total_links,
            "summary": f"{len(target_hosts)} host(s), {total_links} planned symlink(s)",
        },
        plan,
    )


def apply_cli_symlink_plan(
    plan: dict[str, list[Any]],
    *,
    tracking_base: Path | None = None,
    dry_run: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    """Apply a symlink plan and return a normalized mutation summary."""
    result = apply_symlink_plan(
        plan,
        tracking_base=tracking_base or tracking_dir(),
        dry_run=dry_run,
        force=force,
    )
    selected_hosts = sorted(plan)
    total_links = sum(len(items) for items in plan.values())
    errors = list(result.get("errors", []))
    return {
        "selected_hosts": selected_hosts,
        "total_links": total_links,
        "created": len(result.get("created", [])),
        "skipped": len(result.get("skipped", [])),
        "removed": len(result.get("removed", [])),
        "errors": len(errors),
        "ok": bool(result.get("ok", not errors)),
        "dry_run": dry_run,
        "error_messages": [
            str(item.get("error", item)) if isinstance(item, dict) else str(item)
            for item in errors
        ],
    }


def render_cli_symlink_result(
    console: Console,
    *,
    summary: dict[str, Any],
    mutation: dict[str, Any],
    verbose: bool = False,
) -> None:
    """Render a deterministic symlink mutation summary for CLI callers."""
    detail = (
        f"{summary['summary']} | created={mutation['created']} "
        f"skipped={mutation['skipped']} removed={mutation.get('removed', 0)} "
        f"errors={mutation['errors']}"
    )
    if verbose:
        labels = (
            ("created", "would-create" if mutation["dry_run"] else "created"),
            ("skipped", "skipped"),
            ("removed", "would-remove" if mutation["dry_run"] else "removed"),
            ("backups", "backup"),
            ("errors", "error"),
        )
        details = mutation.get("details", {})
        for key, label in labels:
            for item in details.get(key, []):
                if not isinstance(item, dict):
                    console.print(f"[cyan]{label}[/cyan] {item}")
                    continue
                source = str(item.get("source") or "")
                target = str(item.get("target") or "")
                suffix = str(item.get("error") or item.get("reason") or "")
                path_text = f"{source} -> {target}" if source else target
                console.print(
                    f"[cyan]{label}[/cyan] {path_text}"
                    + (f" ({suffix})" if suffix else "")
                )
    if mutation["dry_run"]:
        print_success(console, f"Dry-run symlink plan ready {detail}")
        return
    if mutation["error_messages"]:
        render_issue_list(console, mutation["error_messages"], success_message="")
        return
    print_success(console, f"Applied symlink plan {detail}")


def render_cli_symlink_info(console: Console, *, summary: dict[str, Any]) -> None:
    """Render a lightweight info view from the shared symlink plan."""
    hosts = ", ".join(summary["selected_hosts"]) or summary["current_host"]
    print_success(console, f"Symlink plan for {hosts}: {summary['summary']}")
