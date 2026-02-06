#!/usr/bin/env python3
"""
Symlinks module for dotfile build system.

This module creates symlinks based on the dotsyncrc.json config file.
"""

import argparse
import json
import json5
import os
from pathlib import Path
from .paths import (
    DOTFILES_DIR,
    HOME_DIR,
    config_file,
    tracking_dir,
)
from .builder import get_host, get_hosts
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.text import Text

# -------------------------
# Dracula color palette (hex)
# -------------------------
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

# Semantic aliases (use these in output)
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

# -------------------------
# Helper to color text
# -------------------------
def color(text: str, hex_color: str) -> str:
    """Wrap text in rich hex color markup."""
    return f"[{hex_color}]{text}[/{hex_color}]"


def create_symlinks(hosts=None, dry_run=False, verbose=False, quiet=False, host=None, all_hosts=False):
    """Create symlinks for specified hosts based on dotsyncrc.json."""
    config_file_path = config_file()
    console = Console()
    if quiet:
        console.quiet = True

    if not config_file_path.exists():
        if not quiet:
            console.print(Panel(color(f"Config file {config_file_path} does not exist. Run build first.", COLOR_ERROR),
                                title=color("Error", COLOR_ERROR)))
        return

    try:
        with open(config_file_path, "r") as f:
            config = json5.load(f)
    except Exception as e:
        if not quiet:
            console.print(Panel(color(f"Error reading config file: {e}", COLOR_ERROR), title=color("Error", COLOR_ERROR)))
        return

    current_host = get_host()
    if current_host not in config.get("hosts", {}):
        # If current host not in config, use the first available host
        available_hosts = list(config.get("hosts", {}).keys())
        if available_hosts:
            current_host = available_hosts[0]
        else:
            current_host = None
    hosts = [current_host] if current_host else []

    dotfiles_dir = DOTFILES_DIR
    home_dir = HOME_DIR

    total_created = 0
    total_errors = 0
    errors = []

    for host in hosts:
        if verbose and not quiet:
            console.print(color(f"Creating symlinks for host: {host}", COLOR_HEADER))

        created_symlinks = []

        # Get common files
        common_files = config.get("common", {})

        # Get host-specific files
        host_config = config.get("hosts", {}).get(host, {})
        host_files = host_config.get("files", host_config)

        # --- function-local helper to create a symlink (keeps behavior identical for both common & host-specific) ---
        def _create_for(source: Path, target_path: Path, file_type: str):
            nonlocal total_created, total_errors
            source_str = str(source).replace(str(dotfiles_dir), "$DOTFILES")
            target_str = str(target_path).replace(str(home_dir), "$HOME")

            if dry_run:
                if not quiet:
                    console.print(
                        f"{color('Would create symlink:', COLOR_DIM)} {color(source_str, COLOR_SOURCE)} -> {color(target_str, COLOR_TARGET)}"
                    )
                    if file_type == "file" and "bin" in str(target_path):
                        console.print(color("Would set executable permission", COLOR_EXEC))
                return

            # Ensure parent dir exists
            try:
                target_path.parent.mkdir(parents=True, exist_ok=True)
            except Exception as e:
                total_errors += 1
                errors.append((str(source), str(target_path), f"mkdir error: {e}"))
                return

            # Overwrite logic:
            # - If it's a symlink (even broken) -> remove it
            # - Else if it's a file -> remove it
            # - Else if it's a directory -> record error, do NOT remove
            try:
                if target_path.is_symlink():
                    console.print(color("Overwriting existing symlink:", COLOR_OVERWRITE) + " " + color(target_str, COLOR_TARGET)) if verbose and not quiet else None
                    target_path.unlink()
                elif target_path.exists():
                    if target_path.is_dir():
                        # treat directory collision as error (do not delete directories)
                        total_errors += 1
                        msg = "Target exists and is a directory; refusing to remove directory automatically."
                        errors.append((str(source), str(target_path), msg))
                        console.print(color("Directory collision:", COLOR_ERROR) + " " + color(target_str, COLOR_TARGET)) if verbose and not quiet else None
                        return
                    else:
                        console.print(color("Overwriting existing file:", COLOR_OVERWRITE) + " " + color(target_str, COLOR_TARGET)) if verbose and not quiet else None
                        target_path.unlink()
                # create symlink
                target_path.symlink_to(source)
                if file_type == "file" and "bin" in str(target_path):
                    try:
                        target_path.chmod(0o755)
                    except Exception:
                        # non-fatal; continue
                        pass
                created_symlinks.append(str(target_path))
                total_created += 1
                if verbose and not quiet:
                    console.print(f"{color('Created symlink:', COLOR_CREATED)} {color(source_str, COLOR_SOURCE)} -> {color(target_str, COLOR_TARGET)}")
            except Exception as e:
                total_errors += 1
                errors.append((str(source), str(target_path), str(e)))

        # Process common files
        for rel_path, item in common_files.items():
            if isinstance(item, dict):
                target = item.get("target")
                file_type = item.get("type", "file")
                ignore_hosts = item.get("ignore_hosts", [])
            else:
                # Backward compatibility: item is the target string
                target = item
                file_type = "file"
                ignore_hosts = []

            if target is None:
                continue

            # Skip if current host is in ignore_hosts
            if host in ignore_hosts:
                continue

            source = dotfiles_dir / "common" / rel_path
            target_path = home_dir / target
            _create_for(source, target_path, file_type)

        # Process host-specific files
        for rel_path, item in host_files.items():
            if isinstance(item, dict):
                target = item.get("target")
                file_type = item.get("type", "file")
            else:
                # Backward compatibility: item is the target string
                target = item
                file_type = "file"

            if target is None:
                continue

            source = dotfiles_dir / host / rel_path
            target_path = home_dir / target
            _create_for(source, target_path, file_type)

        # Save tracking file
        if not dry_run:
            tracking_dir_path = tracking_dir()
            tracking_dir_path.mkdir(parents=True, exist_ok=True)
            tracking_file = tracking_dir_path / f"{host}_symlinks.json"
            try:
                with open(tracking_file, "w") as f:
                    json.dump(created_symlinks, f, indent=2)
                if verbose and not quiet:
                    console.print(color("Saved tracking file:", COLOR_INFO) + " " + color(str(tracking_file), COLOR_TARGET))
            except Exception as e:
                if not quiet:
                    console.print(Panel(color(f"Error saving tracking file {tracking_file}: {e}", COLOR_ERROR), title=color("Error", COLOR_ERROR)))

    # Summary
    if not quiet and not dry_run:
        table = Table(title=color("Symlink Creation Summary", COLOR_HEADER))
        table.add_column("Status", style="bold")
        table.add_column("Count", justify="right")
        created_text = color("Created", COLOR_CREATED)
        errors_text = color("Errors", COLOR_ERROR if total_errors else COLOR_GREEN)
        table.add_row(created_text, color(str(total_created), COLOR_CREATED))
        table.add_row(errors_text, color(str(total_errors), COLOR_ERROR if total_errors else COLOR_GREEN))
        console.print(table)

        if errors:
            error_table = Table(title=color("Errors", COLOR_ERROR))
            error_table.add_column("Source", style=color("source", COLOR_DIM))
            error_table.add_column("Target", style=color("target", COLOR_DIM))
            error_table.add_column("Error", style=color("error", COLOR_ERROR))
            for src, tgt, err in errors:
                error_table.add_row(color(src, COLOR_SOURCE), color(tgt, COLOR_TARGET), color(err, COLOR_ERROR))
            console.print(error_table)


def show_symlinks_info():
    """Show configured symlinks and their status."""
    current_host = get_host()
    config_file_path = config_file()

    console = Console()

    if not config_file_path.exists():
        console.print(Panel(color(f"Config file {config_file_path} does not exist. Run build first.", COLOR_ERROR),
                            title=color("Error", COLOR_ERROR)))
        return

    try:
        with open(config_file_path, "r") as f:
            config = json5.load(f)
    except Exception as e:
        console.print(Panel(color(f"Error reading config file: {e}", COLOR_ERROR), title=color("Error", COLOR_ERROR)))
        return

    if current_host not in config.get("hosts", {}):
        console.print(Panel(color(f"Current host {current_host} not in config.", COLOR_WARNING), title=color("Warning", COLOR_WARNING)))
        return

    table = Table(title=color(f"Configured Symlinks for Host: {current_host}", COLOR_HEADER))
    table.add_column("Source", style="bold")
    table.add_column("Target", style="bold")
    table.add_column("Status", style="bold")

    dotfiles_dir = DOTFILES_DIR
    home_dir = HOME_DIR

    # Get common files
    common_files = config.get("common", {})

    # Get host-specific files
    host_config = config.get("hosts", {}).get(current_host, {})
    host_files = host_config.get("files", host_config)

    # Process common files
    for rel_path, item in common_files.items():
        if isinstance(item, dict):
            target = item.get("target")
            file_type = item.get("type", "file")
            ignore_hosts = item.get("ignore_hosts", [])
        else:
            target = item
            file_type = "file"
            ignore_hosts = []

        if target is None:
            continue

        # Skip if current host is in ignore_hosts
        if current_host in ignore_hosts:
            continue

        source = dotfiles_dir / "common" / rel_path
        target_path = home_dir / target

        source_str = str(source).replace(str(dotfiles_dir), "$DOTFILES")
        target_str = str(target_path).replace(str(home_dir), "$HOME")

        if target_path.exists() or target_path.is_symlink():
            if target_path.is_symlink():
                try:
                    linked_source = os.readlink(str(target_path))
                    # convert to Path for comparison convenience
                    linked_source_path = Path(linked_source)
                    expected = source
                    if linked_source_path == expected or Path(linked_source_path).resolve() == expected.resolve():
                        status = color("✓ OK", COLOR_CREATED)
                    else:
                        status = color(f"✗ Points to wrong source: {linked_source}", COLOR_ERROR)
                except Exception as e:
                    status = color(f"✗ Error reading link: {str(e)}", COLOR_ERROR)
            else:
                status = color("✗ Exists but not a symlink", COLOR_ERROR)
        else:
            status = color("Not Created", COLOR_WARNING)

        table.add_row(color(source_str, COLOR_SOURCE), color(target_str, COLOR_TARGET), status)

    # Process host-specific files
    for rel_path, item in host_files.items():
        if isinstance(item, dict):
            target = item.get("target")
            file_type = item.get("type", "file")
        else:
            # Backward compatibility: item is the target string
            target = item
            file_type = "file"

        if target is None:
            continue

        source = dotfiles_dir / current_host / rel_path
        target_path = home_dir / target

        source_str = str(source).replace(str(dotfiles_dir), "$DOTFILES")
        target_str = str(target_path).replace(str(home_dir), "$HOME")

        if target_path.exists() or target_path.is_symlink():
            if target_path.is_symlink():
                try:
                    linked_source = os.readlink(str(target_path))
                    linked_source_path = Path(linked_source)
                    expected = source
                    if linked_source_path == expected or Path(linked_source_path).resolve() == expected.resolve():
                        status = color("✓ OK", COLOR_CREATED)
                    else:
                        status = color(f"✗ Points to wrong source: {linked_source}", COLOR_ERROR)
                except Exception as e:
                    status = color(f"✗ Error reading link: {str(e)}", COLOR_ERROR)
            else:
                status = color("✗ Exists but not a symlink", COLOR_ERROR)
        else:
            status = color("Not Created", COLOR_WARNING)

        table.add_row(color(source_str, COLOR_SOURCE), color(target_str, COLOR_TARGET), status)

    console.print(table)
