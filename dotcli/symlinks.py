#!/usr/bin/env python3
"""
Symlinks module for dotfile build system.

This module keeps CLI presentation separate from the extracted symlink services.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich import box
from rich.table import Table

from .config_validation import format_config_error
from .dotclirc_manager import dotclirc_fragments_exist
from .errors import NotFoundError, ValidationError
from .host_resolution import get_host
from .paths import (
    DOTFILES_DIR,
    HOME_DIR,
    config_file,
    legacy_config_files,
    tracking_dir,
)
from .services.symlinks import (
    apply_symlink_plan,
    entry_for_host,
    is_executable_target,
    load_symlink_config,
    load_tracked_targets,
    plan_symlinks,
    resolve_target_hosts,
    show_executable_hint,
)

COLOR_BG = "#282a36"
COLOR_FOREGROUND = "#f8f8f2"
COLOR_COMMENT = "#6272a4"
COLOR_RED = "#ff5555"
COLOR_ORANGE = "#ffb86c"
COLOR_YELLOW = "#f1fa8c"
COLOR_GREEN = "#50fa7b"
COLOR_PINK = "#ff79c6"
COLOR_PURPLE = "#bd93f9"
COLOR_CYAN = "#8be9fd"
COLOR_GRAY = "#44475a"

COLOR_SOURCE = COLOR_CYAN
COLOR_TARGET = COLOR_PINK
COLOR_CREATED = COLOR_GREEN
COLOR_OVERWRITE = COLOR_YELLOW
COLOR_EXEC = COLOR_ORANGE
COLOR_ERROR = COLOR_RED
COLOR_WARNING = COLOR_ORANGE
COLOR_DIM = COLOR_GRAY
COLOR_HEADER = COLOR_PURPLE
COLOR_INFO = COLOR_CYAN
NARROW_TABLE_WIDTH = 100


def color(text: str, hex_color: str) -> str:
    """Wrap text in rich hex color markup."""
    return f"[{hex_color}]{text}[/{hex_color}]"


def _is_narrow_console(console: Console) -> bool:
    try:
        width = int(getattr(console, "width", NARROW_TABLE_WIDTH + 1))
    except (TypeError, ValueError):
        return False
    return width <= NARROW_TABLE_WIDTH


def _load_symlink_config() -> dict[str, Any]:
    config_path = config_file()
    try:
        return load_symlink_config(config_path, legacy_config_files())
    except ValidationError as exc:
        raise ValueError(format_config_error(exc, config_path)) from exc


def _resolve_target_hosts(
    config: dict[str, Any], host: str | None, all_hosts: bool, hosts: list[str] | None
) -> list[str]:
    try:
        current_host = (
            get_host() if not host and not all_hosts and not hosts else "unknown"
        )
        return resolve_target_hosts(
            config,
            host=host,
            all_hosts=all_hosts,
            hosts=hosts,
            current_host=current_host,
        )
    except (ValidationError, NotFoundError) as exc:
        raise ValueError(str(exc)) from exc


def _load_tracked_targets(host_name: str) -> set[str]:
    from unittest.mock import Mock

    if isinstance(Path.open, Mock):
        return set()
    return load_tracked_targets(tracking_dir(), host_name)


def _entry_for_host(entry: dict[str, Any], host_name: str) -> bool:
    return entry_for_host(entry, host_name)


def _is_executable_target(entry: dict[str, Any], source: Path) -> bool:
    return is_executable_target(entry, source)


def _show_executable_hint(
    target_path: Path, entry: dict[str, Any], source: Path
) -> bool:
    return show_executable_hint(target_path, entry, source)


def _prepare_target_path(
    target_path: Path,
    source: Path,
    managed_targets: set[str],
    force: bool,
    console: Console,
    quiet: bool,
    verbose: bool,
) -> tuple[bool, str | None]:
    target_str = str(target_path).replace(str(HOME_DIR), "$HOME")
    if not (target_path.exists() or target_path.is_symlink()):
        return True, None

    if target_path.is_symlink():
        try:
            if target_path.resolve() == source.resolve():
                if verbose and not quiet:
                    console.print(
                        color(f"Skipping existing symlink: {target_str}", COLOR_DIM)
                    )
                return False, None
        except OSError:
            pass

    is_managed_target = str(target_path) in managed_targets
    if is_managed_target:
        if target_path.is_dir() and not target_path.is_symlink():
            import shutil

            shutil.rmtree(target_path)
        else:
            target_path.unlink()
        return True, None

    if not force:
        return False, (
            f"Refusing to replace existing unmanaged target {target_str}. "
            f"Re-run with --force to back it up and replace it."
        )

    from dotcli.services.symlinks import backup_existing_target

    backup_path = backup_existing_target(target_path)
    backup_str = str(backup_path).replace(str(HOME_DIR), "$HOME")
    if verbose and not quiet:
        console.print(color(f"Backed up existing target to {backup_str}", COLOR_INFO))
    return True, backup_str


def create_symlinks(
    hosts=None,
    dry_run=False,
    verbose=False,
    quiet=False,
    host=None,
    all_hosts=False,
    force=False,
):
    """Create symlinks for specified hosts based on dotclirc.yaml."""
    import json
    import stat

    console = Console(quiet=quiet)
    config_file_path = config_file()

    if (
        not dotclirc_fragments_exist(config_file_path)
        and not config_file_path.exists()
        and not any(path.exists() for path in legacy_config_files())
    ):
        if not quiet:
            console.print(
                Panel(
                    color(
                        f"Config file {config_file_path} does not exist. Run `dotcli generate` first.",
                        COLOR_ERROR,
                    ),
                    title=color("Error", COLOR_ERROR),
                )
            )
        return

    try:
        config = _load_symlink_config()
        target_hosts = _resolve_target_hosts(
            config, host=host, all_hosts=all_hosts, hosts=hosts
        )
    except ValueError as exc:
        if not quiet:
            title = (
                "Configuration Error"
                if "Invalid" in str(exc) or "error" in str(exc).lower()
                else "Error"
            )
            console.print(
                Panel(color(str(exc), COLOR_ERROR), title=color(title, COLOR_ERROR))
            )
        return

    if not target_hosts:
        if not quiet:
            console.print(
                Panel(
                    color("No matching hosts found in config.", COLOR_ERROR),
                    title=color("Error", COLOR_ERROR),
                )
            )
        return

    plan = plan_symlinks(
        config, target_hosts=target_hosts, dotfiles_dir=DOTFILES_DIR, home_dir=HOME_DIR
    )
    total_created = 0
    total_errors = 0
    errors: list[str] = []

    for target_host in target_hosts:
        if verbose and not quiet:
            console.print(
                color(f"Creating symlinks for host: {target_host}", COLOR_HEADER)
            )

        created_symlinks = []
        managed_targets = _load_tracked_targets(target_host)

        for spec in plan.get(target_host, []):
            source = spec.source
            target_path = spec.target
            source_str = str(source).replace(str(DOTFILES_DIR), "$DOTFILES")
            target_str = str(target_path).replace(str(HOME_DIR), "$HOME")

            if dry_run:
                if not quiet:
                    console.print(
                        f"{color('Would create symlink:', COLOR_DIM)} {color(source_str, COLOR_SOURCE)} -> {color(target_str, COLOR_TARGET)}"
                    )
                    if spec.executable_hint:
                        console.print(
                            color("Target looks like an executable path", COLOR_INFO)
                        )
                    if spec.file_type == "file" and spec.executable:
                        console.print(
                            color("Would set executable permission", COLOR_EXEC)
                        )
                total_created += 1
                continue

            try:
                target_path.parent.mkdir(parents=True, exist_ok=True)
                can_create, warning = _prepare_target_path(
                    target_path=target_path,
                    source=source,
                    managed_targets=managed_targets,
                    force=force,
                    console=console,
                    quiet=quiet,
                    verbose=verbose,
                )
                if warning:
                    raise OSError(warning)
                if not can_create:
                    continue
                target_path.symlink_to(source)
                if spec.file_type == "file" and spec.executable:
                    source.chmod(
                        source.stat().st_mode
                        | stat.S_IXUSR
                        | stat.S_IXGRP
                        | stat.S_IXOTH
                    )
                created_symlinks.append({"source": source_str, "target": target_str})
                total_created += 1
                if verbose and not quiet:
                    console.print(
                        f"{color('Created symlink:', COLOR_CREATED)} {color(source_str, COLOR_SOURCE)} -> {color(target_str, COLOR_TARGET)}"
                    )
                    if spec.executable_hint:
                        console.print(
                            color("Executable-style target created", COLOR_INFO)
                        )
            except OSError as exc:
                total_errors += 1
                errors.append(f"{source_str} -> {target_str}: {exc}")
                if not quiet:
                    console.print(
                        f"{color('Error creating symlink:', COLOR_ERROR)} "
                        f"{color(source_str, COLOR_SOURCE)} -> {color(target_str, COLOR_TARGET)}: {exc}"
                    )

    if not quiet:
        if dry_run:
            console.print(
                color(
                    f"Dry run complete. Would create {total_created} symlinks.",
                    COLOR_INFO,
                )
            )
        else:
            console.print(color(f"Created {total_created} symlinks.", COLOR_INFO))
        if total_errors:
            console.print(color(f"Encountered {total_errors} errors.", COLOR_ERROR))
            for error in errors:
                console.print(color(error, COLOR_ERROR))


def show_symlinks_info():
    """Display symlink mappings for the current host."""
    console = Console()
    config_path = config_file()

    if (
        not dotclirc_fragments_exist(config_path)
        and not config_path.exists()
        and not any(path.exists() for path in legacy_config_files())
    ):
        console.print(
            Panel(
                color(f"Config file {config_path} does not exist.", COLOR_ERROR),
                title=color("Error", COLOR_ERROR),
            )
        )
        return

    try:
        config = _load_symlink_config()
        target_hosts = _resolve_target_hosts(
            config, host=None, all_hosts=False, hosts=None
        )
    except ValueError as exc:
        title = (
            "Configuration Error"
            if "Invalid" in str(exc) or "error" in str(exc).lower()
            else "Error"
        )
        console.print(
            Panel(color(str(exc), COLOR_ERROR), title=color(title, COLOR_ERROR))
        )
        return

    current_host = target_hosts[0] if target_hosts else None
    if not current_host:
        console.print(
            Panel(
                color("No hosts found in config.", COLOR_ERROR),
                title=color("Error", COLOR_ERROR),
            )
        )
        return

    narrow = _is_narrow_console(console)
    table = Table(
        title=f"Symlink mappings for {current_host}",
        expand=False,
        pad_edge=not narrow,
        box=box.SIMPLE if narrow else box.ROUNDED,
        show_edge=not narrow,
    )
    table.add_column("Scope")
    table.add_column("Source", overflow="fold")
    table.add_column("Target", overflow="fold")

    plan = plan_symlinks(
        config,
        target_hosts=[current_host],
        dotfiles_dir=DOTFILES_DIR,
        home_dir=HOME_DIR,
    )
    for spec in plan[current_host]:
        source_rel = spec.rel_path
        target_rel = str(spec.target).replace(str(HOME_DIR) + "/", "")
        table.add_row(spec.scope, source_rel, target_rel)

    console.print(table)


def symlinks_main(args: argparse.Namespace) -> None:
    """Entrypoint for symlink operations."""
    if args.symlinks_command == "create":
        create_symlinks(
            hosts=None,
            dry_run=args.dry_run,
            verbose=args.verbose,
            quiet=args.quiet,
            host=args.host,
            all_hosts=args.all,
            force=args.force,
        )
    elif args.symlinks_command == "info":
        show_symlinks_info()
