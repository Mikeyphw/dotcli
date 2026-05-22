#!/usr/bin/env python3
"""
Symlinks module for dotfile build system.

This module creates symlinks based on the dotclirc.yaml config file.
"""

from __future__ import annotations

import argparse
import json
import shutil
import stat
from datetime import datetime
import os
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich import box
from rich.table import Table
from rich.text import Text

from .builder import get_hosts
from .config_validation import format_config_error
from .dotclirc_manager import dotclirc_fragments_exist, load_dotclirc
from .host_resolution import get_host
from .paths import DOTFILES_DIR, HOME_DIR, config_file, legacy_config_files, tracking_dir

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
    return console.width <= NARROW_TABLE_WIDTH


def _load_symlink_config() -> dict[str, Any]:
    config_path = config_file()
    try:
        data = load_dotclirc(config_path, legacy_config_files())
    except (OSError, RuntimeError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError(format_config_error(exc, config_path)) from exc
    return dict(data)



def _resolve_target_hosts(config: dict[str, Any], host: str | None, all_hosts: bool, hosts: list[str] | None) -> list[str]:
    available_hosts = list(config.get("hosts", {}).keys())
    if hosts:
        unknown = [name for name in hosts if name not in available_hosts]
        if unknown:
            raise ValueError(f"Unknown host(s): {', '.join(unknown)}")
        return hosts
    if all_hosts:
        return available_hosts
    if host:
        if host not in available_hosts:
            raise ValueError(f"Host '{host}' not found in config")
        return [host]
    current_host = get_host()
    if current_host in available_hosts:
        return [current_host]
    raise ValueError(
        f"Current host '{current_host}' not found in config. Use --for-host to choose a host or --all-hosts for all hosts."
    )


def _source_has_shebang(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        with path.open("rb") as handle:
            return handle.read(2) == b"#!"
    except OSError:
        return False


def _source_is_probably_binary(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        with path.open("rb") as handle:
            return b"\x00" in handle.read(4096)
    except OSError:
        return False


def _entry_for_host(entry: dict[str, Any], host_name: str) -> bool:
    only_hosts = set(entry.get("only_hosts", []) or [])
    exclude_hosts = set(entry.get("exclude_hosts", []) or entry.get("ignore_hosts", []) or [])
    if only_hosts and host_name not in only_hosts:
        return False
    if host_name in exclude_hosts:
        return False
    return True


def _is_executable_target(entry: dict[str, Any], source: Path) -> bool:
    if "executable" in entry:
        return bool(entry["executable"])
    return source.is_file() and os.access(source, os.X_OK) and (_source_has_shebang(source) or _source_is_probably_binary(source))


def _load_tracked_targets(host_name: str) -> set[str]:
    tracking_file = tracking_dir() / f"{host_name}_symlinks.json"
    if not tracking_file.exists():
        return set()
    try:
        with tracking_file.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, TypeError, json.JSONDecodeError):
        return set()
    if not isinstance(data, list):
        return set()
    return {str(item.get("target")) for item in data if isinstance(item, dict) and isinstance(item.get("target"), str)}


def _backup_existing_target(target_path: Path) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    backup_path = target_path.with_name(f"{target_path.name}.backup-{timestamp}")
    counter = 1
    while backup_path.exists():
        backup_path = target_path.with_name(f"{target_path.name}.backup-{timestamp}-{counter}")
        counter += 1
    shutil.move(str(target_path), str(backup_path))
    return backup_path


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
                    console.print(color(f"Skipping existing symlink: {target_str}", COLOR_DIM))
                return False, None
        except OSError:
            pass

    is_managed_target = str(target_path) in managed_targets
    if is_managed_target:
        if target_path.is_dir() and not target_path.is_symlink():
            shutil.rmtree(target_path)
        else:
            target_path.unlink()
        return True, None

    if not force:
        return False, (
            f"Refusing to replace existing unmanaged target {target_str}. "
            f"Re-run with --force to back it up and replace it."
        )

    backup_path = _backup_existing_target(target_path)
    backup_str = str(backup_path).replace(str(HOME_DIR), "$HOME")
    if verbose and not quiet:
        console.print(color(f"Backed up existing target to {backup_str}", COLOR_INFO))
    return True, backup_str


def _show_executable_hint(target_path: Path, entry: dict[str, Any], source: Path) -> bool:
    if bool(entry.get("executable")):
        return True
    return ".local" in target_path.parts and "bin" in target_path.parts and source.is_file()


def create_symlinks(hosts=None, dry_run=False, verbose=False, quiet=False, host=None, all_hosts=False, force=False):
    """Create symlinks for specified hosts based on dotclirc.yaml."""
    console = Console(quiet=quiet)
    config_file_path = config_file()

    if not dotclirc_fragments_exist(config_file_path) and not config_file_path.exists() and not any(path.exists() for path in legacy_config_files()):
        if not quiet:
            console.print(
                Panel(
                    color(f"Config file {config_file_path} does not exist. Run `dotcli generate` first.", COLOR_ERROR),
                    title=color("Error", COLOR_ERROR),
                )
            )
        return
 
    try:
        config = _load_symlink_config()
    except ValueError as exc:
        if not quiet:
            console.print(Panel(color(str(exc), COLOR_ERROR), title=color("Configuration Error", COLOR_ERROR)))
        return

    try:
        target_hosts = _resolve_target_hosts(config, host=host, all_hosts=all_hosts, hosts=hosts)
    except ValueError as exc:
        if not quiet:
            console.print(Panel(color(str(exc), COLOR_ERROR), title=color("Error", COLOR_ERROR)))
        return
    if not target_hosts:
        if not quiet:
            console.print(Panel(color("No matching hosts found in config.", COLOR_ERROR), title=color("Error", COLOR_ERROR)))
        return

    dotfiles_dir = DOTFILES_DIR
    home_dir = HOME_DIR
    total_created = 0
    total_errors = 0
    errors: list[str] = []

    for target_host in target_hosts:
        if verbose and not quiet:
            console.print(color(f"Creating symlinks for host: {target_host}", COLOR_HEADER))

        created_symlinks = []
        managed_targets = _load_tracked_targets(target_host)
        common_files = config.get("common", {})
        host_config = config.get("hosts", {}).get(target_host, {})
        host_files = host_config.get("files", host_config)

        def _create_for(source: Path, target_path: Path, entry: dict[str, Any], file_type: str) -> None:
            nonlocal total_created, total_errors
            source_str = str(source).replace(str(dotfiles_dir), "$DOTFILES")
            target_str = str(target_path).replace(str(home_dir), "$HOME")

            if dry_run:
                if not quiet:
                    console.print(
                        f"{color('Would create symlink:', COLOR_DIM)} {color(source_str, COLOR_SOURCE)} -> {color(target_str, COLOR_TARGET)}"
                    )
                    if _show_executable_hint(target_path, entry, source):
                        console.print(color("Target looks like an executable path", COLOR_INFO))
                    if file_type == "file" and _is_executable_target(entry, source):
                        console.print(color("Would set executable permission", COLOR_EXEC))
                return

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
                    return
                target_path.symlink_to(source)
                if file_type == "file" and _is_executable_target(entry, source):
                    source.chmod(source.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
                created_symlinks.append({"source": source_str, "target": target_str})
                total_created += 1
                if verbose and not quiet:
                    console.print(
                        f"{color('Created symlink:', COLOR_CREATED)} {color(source_str, COLOR_SOURCE)} -> {color(target_str, COLOR_TARGET)}"
                    )
                    if _show_executable_hint(target_path, entry, source):
                        console.print(color("Executable-style target created", COLOR_INFO))
            except OSError as exc:
                total_errors += 1
                errors.append(f"{source_str} -> {target_str}: {exc}")
                if not quiet:
                    console.print(
                        f"{color('Error creating symlink:', COLOR_ERROR)} "
                        f"{color(source_str, COLOR_SOURCE)} -> {color(target_str, COLOR_TARGET)}: {exc}"
                    )

        for rel_path, item in common_files.items():
            if not isinstance(item, dict):
                item = {"target": item, "type": "file"}
            if not _entry_for_host(item, target_host):
                continue
            target = item.get("target")
            file_type = item.get("type", "file")
            source = dotfiles_dir / "common" / rel_path
            target_path = home_dir / target if target else home_dir / rel_path
            _create_for(source, target_path, item, file_type)

        for rel_path, item in host_files.items():
            if not isinstance(item, dict):
                item = {"target": item, "type": "file"}
            target = item.get("target")
            file_type = item.get("type", "file")
            source = dotfiles_dir / target_host / rel_path
            target_path = home_dir / target if target else home_dir / rel_path
            _create_for(source, target_path, item, file_type)

        if not dry_run:
            tracking_path = tracking_dir()
            tracking_path.mkdir(parents=True, exist_ok=True)
            tracking_file = tracking_path / f"{target_host}_symlinks.json"
            with tracking_file.open("w", encoding="utf-8") as handle:
                json.dump(created_symlinks, handle, indent=2)

    if not quiet:
        if dry_run:
            console.print(color(f"Dry run complete. Would create {total_created} symlinks.", COLOR_INFO))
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

    if not dotclirc_fragments_exist(config_path) and not config_path.exists() and not any(path.exists() for path in legacy_config_files()):
        console.print(Panel(color(f"Config file {config_path} does not exist.", COLOR_ERROR), title=color("Error", COLOR_ERROR)))
        return

    try:
        config = _load_symlink_config()
    except ValueError as exc:
        console.print(Panel(color(str(exc), COLOR_ERROR), title=color("Configuration Error", COLOR_ERROR)))
        return

    target_hosts = _resolve_target_hosts(config, host=None, all_hosts=False, hosts=None)
    current_host = target_hosts[0] if target_hosts else None
    if not current_host:
        console.print(Panel(color("No hosts found in config.", COLOR_ERROR), title=color("Error", COLOR_ERROR)))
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

    common_files = config.get("common", {})
    host_config = config.get("hosts", {}).get(current_host, {})
    host_files = host_config.get("files", host_config)

    for rel_path, item in common_files.items():
        if not isinstance(item, dict):
            item = {"target": item}
        if not _entry_for_host(item, current_host):
            continue
        table.add_row("common", rel_path, str(item.get("target", rel_path)))

    for rel_path, item in host_files.items():
        if not isinstance(item, dict):
            item = {"target": item}
        table.add_row(current_host, rel_path, str(item.get("target", rel_path)))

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
