"""Transactional host command handler."""

from __future__ import annotations

import argparse
from pathlib import Path

from rich.console import Console

from dotcli.cli.dispatch import handle_host_command as _legacy_handle_host_command
from dotcli.cli.presenters import render_host_scaffold_result
from dotcli.execution_progress import local_operation
from dotcli.paths import config_file, legacy_config_files
from dotcli.services.host_lifecycle import (
    apply_host_add,
    apply_host_remove,
    load_host_inputs_read_only,
    plan_host_add,
    plan_host_remove,
)


def handle_host_command(
    args: argparse.Namespace,
    *,
    console: Console,
    parser: argparse.ArgumentParser,
    get_current_host,
    load_dotclirc_manifest,
    ensure_dotclirc_host_block,
    open_in_editor,
    dotfiles_dir: Path,
    hosts_manifest_path: Path,
    legacy_hosts_paths: list[Path],
) -> int | None:
    sub = getattr(args, "host_command", None)
    if sub not in {"add", "remove"}:
        return _legacy_handle_host_command(
            args,
            console=console,
            parser=parser,
            get_current_host=get_current_host,
            load_dotclirc_manifest=load_dotclirc_manifest,
            ensure_dotclirc_host_block=ensure_dotclirc_host_block,
            open_in_editor=open_in_editor,
            dotfiles_dir=dotfiles_dir,
            hosts_manifest_path=hosts_manifest_path,
            legacy_hosts_paths=legacy_hosts_paths,
        )

    config_path = Path(config_file())
    config_legacy_paths = list(legacy_config_files())
    hosts_data, dotclirc_data = load_host_inputs_read_only(
        hosts_path=hosts_manifest_path,
        legacy_hosts_paths=legacy_hosts_paths,
        config_path=config_path,
        legacy_config_paths=config_legacy_paths,
    )

    if sub == "add":
        plan = plan_host_add(
            host_name=args.host,
            hosts_data=hosts_data,
            dotclirc_data=dotclirc_data,
            hosts_path=hosts_manifest_path,
            config_path=config_path,
            dotfiles_dir=dotfiles_dir,
            user=args.user,
            ip=args.ip,
            port=int(args.port),
            home=args.home,
            disabled=bool(getattr(args, "disabled", False)),
            kind=getattr(args, "kind", None),
            ssh_host=getattr(args, "ssh_host", None),
            chroot_path=getattr(args, "chroot_path", None),
            wake_method=getattr(args, "wake_method", None),
            wake_port=getattr(args, "wake_port", None),
            update=bool(getattr(args, "update", False)),
            force=bool(getattr(args, "force", False)),
            ensure_host_block=ensure_dotclirc_host_block,
        )
        if bool(getattr(args, "dry_run", False)):
            console.print(
                f"[green]Would register host[/green] {plan.host} in {plan.hosts_path}"
            )
            console.print(
                f"[green]Would update Dotclirc host state[/green] for {plan.host}"
            )
            render_host_scaffold_result(console, plan.scaffold or {}, dry_run=True)
            return 0

        fragment = local_operation(
            apply_host_add, plan, force=bool(getattr(args, "force", False))
        )
        console.print(f"[green]Registered host[/green] {plan.host}")
        if bool(getattr(args, "verbose", False)):
            console.print(f"[cyan]Updated[/cyan] {plan.hosts_path}")
            console.print(f"[cyan]Updated[/cyan] {fragment}")
        render_host_scaffold_result(console, plan.scaffold or {}, dry_run=False)
        return 0

    plan = plan_host_remove(
        host_name=args.host,
        hosts_data=hosts_data,
        dotclirc_data=dotclirc_data,
        hosts_path=hosts_manifest_path,
        config_path=config_path,
        dotfiles_dir=dotfiles_dir,
        if_exists=bool(getattr(args, "if_exists", False)),
    )
    if bool(getattr(args, "dry_run", False)):
        if plan.changed:
            console.print(f"[green]Would remove host registration[/green] {plan.host}")
            console.print(
                f"[green]Would remove Dotclirc host state[/green] {plan.host}"
            )
        else:
            console.print(f"[yellow]Host already absent[/yellow] {plan.host}")
        if plan.host_root.exists():
            console.print(
                f"[yellow]Scaffold would be left intact[/yellow] {plan.host_root}"
            )
        return 0

    removed_fragment = (
        local_operation(apply_host_remove, plan)
        if plan.changed
        else apply_host_remove(plan)
    )
    if plan.changed:
        console.print(f"[green]Removed host registration[/green] {plan.host}")
        console.print(f"[cyan]Removed dotclirc host fragment[/cyan] {removed_fragment}")
    else:
        console.print(f"[yellow]Host already absent[/yellow] {plan.host}")
    if plan.host_root.exists():
        console.print(f"[yellow]Scaffold left intact[/yellow] {plan.host_root}")
    return 0


__all__ = ["handle_host_command"]
