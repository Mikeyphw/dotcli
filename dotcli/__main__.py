#!/usr/bin/env python3
"""
CLI tool for dotfile build system.

Provides subcommands for building dotfiles and creating symlinks.
"""

import argparse
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from rich.console import Console
from rich.table import Table
from rich.theme import Theme
from .builder import build_main
from .symlinks import create_symlinks, get_host, get_hosts, show_symlinks_info
from .rsync import rsync_sync_main, rsync_exec_main
from .git import git_push_main, git_pull_main, resolve_conflicts_main
from .config_io import dump_yaml, load_yaml_with_legacy_migration
from .paths import DOTFILES_DIR, config_file, legacy_config_files, hosts_file, legacy_hosts_files
from .config_validation import format_config_error, validate_dotclirc_config, validate_hosts_config
from .zsh import (
    add_group,
    add_plugin,
    completion_candidates,
    completion_doctor,
    completion_install,
    completion_script,
    group_rows,
    hook_status,
    install_hook,
    load_zsh_plugins_manifest,
    move_plugin,
    plugin_rows,
    remove_group,
    remove_hook,
    remove_plugin,
    render_zsh,
    resolve_plugins,
    rename_group,
    set_group_enabled,
    set_plugin_enabled,
    source_order,
    zsh_doctor,
)

# Dracula theme colors for fzf
DRACULA_BG = "#282a36"
DRACULA_FG = "#f8f8f2"
DRACULA_BG_HIGHLIGHT = "#44475a"
DRACULA_FG_HIGHLIGHT = "#8be9fd"
DRACULA_INFO = "#6272a4"
DRACULA_BORDER = "#6272a4"
DRACULA_PROMPT = "#50fa7b"
DRACULA_POINTER = "#ff79c6"
DRACULA_MARKER = "#ff5555"
DRACULA_SPINNER = "#ffb86c"
DRACULA_HEADER = "#bd93f9"

# Custom theme using DRACULA colors
dracula_theme = Theme({
    "red": DRACULA_MARKER,
    "yellow": DRACULA_SPINNER,
    "green": DRACULA_PROMPT,
    "blue": DRACULA_FG_HIGHLIGHT,
    "cyan": DRACULA_INFO,
    "magenta": DRACULA_HEADER,
    "white": DRACULA_FG,
})

console = Console(theme=dracula_theme)

HOST_SCAFFOLD_FILES = {
    "home_sourcing/aliases.sh": "# Host aliases for {host}.\n",
    "home_sourcing/exports.sh": "# Host environment for {host}.\n",
    "home_sourcing/functions.sh": "# Host functions for {host}.\n",
    "home_sourcing/autostart.sh": "# Host autostart for {host}.\n",
    "sourcing/20-host-shell.zsh": "# Host-specific zsh state for {host}.\n",
}


def _load_hosts_manifest() -> tuple[Path, dict]:
    path = Path(hosts_file())
    data = load_yaml_with_legacy_migration(path, legacy_hosts_files())
    validate_hosts_config(data, path)
    return path, dict(data)


def _load_dotclirc_manifest() -> tuple[Path, dict]:
    path = Path(config_file())
    data = load_yaml_with_legacy_migration(path, legacy_config_files())
    validate_dotclirc_config(data, path)
    return path, dict(data)


def _default_dotclirc_host_files(host: str) -> dict:
    files = {
        "home_sourcing/autostart.sh": {
            "target": ".autostart",
            "type": "file",
            "category": "home_sourcing",
            "sourced": True,
        },
        "home_sourcing/aliases.sh": {
            "target": ".aliases",
            "type": "file",
            "category": "home_sourcing",
            "sourced": True,
        },
        "home_sourcing/functions.sh": {
            "target": ".functions",
            "type": "file",
            "category": "home_sourcing",
            "sourced": True,
        },
        "home_sourcing/exports.sh": {
            "target": ".exports",
            "type": "file",
            "category": "home_sourcing",
            "sourced": True,
        },
        "completions": {
            "target": ".completions/specific",
            "type": "dir",
        },
        "bin": {
            "target": ".local/bin/specific",
            "type": "dir",
        },
    }
    if host not in {"termux", "chroot_env", "manjaro_chroot"}:
        files["sourcing/20-host-shell.zsh"] = {
            "target": f".config/dotcli/hosts/{host}/20-host-shell.zsh",
            "type": "file",
            "category": "sourcing",
            "sourced": True,
        }
    return files


def _ensure_dotclirc_host_block(config: dict, host: str) -> None:
    hosts = config.setdefault("hosts", {})
    host_entry = hosts.setdefault(host, {})
    files = host_entry.setdefault("files", {})
    for rel_path, entry in _default_dotclirc_host_files(host).items():
        files.setdefault(rel_path, entry)


def _host_metadata_from_args(args: argparse.Namespace) -> dict:
    metadata = {
        "enabled": not getattr(args, "disabled", False),
        "user": args.user,
        "ip": args.ip,
        "port": int(args.port),
        "home": args.home,
    }
    optional_fields = ("kind", "ssh_host", "chroot_path", "wake_method", "wake_port")
    for field in optional_fields:
        value = getattr(args, field, None)
        if value is not None:
            metadata[field] = value
    return metadata


def _write_host_scaffold(host: str, force: bool = False, dry_run: bool = False) -> dict[str, list[Path]]:
    host_root = DOTFILES_DIR / host
    created: list[Path] = []
    skipped: list[Path] = []
    overwritten: list[Path] = []
    for rel_dir in ("bin", "completions"):
        dir_path = host_root / rel_dir
        if not dir_path.exists():
            if dry_run:
                created.append(dir_path)
            else:
                dir_path.mkdir(parents=True, exist_ok=True)
                created.append(dir_path)
    for rel_path, template in HOST_SCAFFOLD_FILES.items():
        target = host_root / rel_path
        content = template.format(host=host)
        if target.exists():
            existing = target.read_text(encoding="utf-8")
            if existing and not force:
                skipped.append(target)
                continue
            if dry_run:
                overwritten.append(target)
                continue
            target.write_text(content, encoding="utf-8")
            overwritten.append(target)
            continue
        if dry_run:
            created.append(target)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        created.append(target)
    return {"created": created, "skipped": skipped, "overwritten": overwritten}


def _print_host_scaffold_result(result: dict[str, list[Path]], dry_run: bool = False) -> None:
    verb = "Would create" if dry_run else "Created"
    replace_verb = "Would overwrite" if dry_run else "Overwrote"
    for path in result["created"]:
        console.print(f"[green]{verb}[/green] {path}")
    for path in result["overwritten"]:
        console.print(f"[yellow]{replace_verb}[/yellow] {path}")
    for path in result["skipped"]:
        console.print(f"[cyan]Skipped existing[/cyan] {path}")


def _open_in_editor(path: Path) -> None:
    editor = os.environ.get("EDITOR", "").strip()
    if not editor:
        raise ValueError("$EDITOR is not set")
    command = shlex.split(editor)
    if not command:
        raise ValueError("$EDITOR is invalid")
    subprocess.run([*command, str(path)], check=True)


def _prompt_host_selection(include_all: bool = True) -> list[str]:
    hosts = get_hosts()
    if not hosts:
        console.print("[yellow]No hosts available.[/yellow]")
        return []
    options = ["Current Host"] + hosts
    if include_all:
        options.insert(1, "All Hosts")
    selected = run_fzf(options, "Select host scope: ")
    if selected == "Current Host":
        return []
    if selected == "All Hosts":
        return ["-a"]
    if selected:
        return ["-H", selected]
    return []


def prune_backups(verbose: bool = False, quiet: bool = False) -> int:
    matches = []
    for root, _, files in os.walk(DOTFILES_DIR):
        for name in files:
            if name.endswith(".bak"):
                matches.append(Path(root) / name)
    removed = 0
    for path in matches:
        try:
            path.unlink()
            removed += 1
            if verbose and not quiet:
                console.print(f"[green]Removed[/green] {path}")
        except OSError as exc:
            if not quiet:
                console.print(f"[red]Failed to remove {path}: {exc}[/red]")
    if not quiet:
        console.print(f"Removed {removed} backup file(s).")
    return removed



def run_fzf(options, prompt="Select an option:"):
    """Run fzf with single selection using Dracula theme."""
    if not options:
        return None

    # Build fzf command with Dracula colors
    cmd = [
        "fzf",
        "--prompt", prompt,
        "--color",
        f"bg:{DRACULA_BG},fg:{DRACULA_FG},bg+:{DRACULA_BG_HIGHLIGHT},fg+:{DRACULA_FG_HIGHLIGHT},info:{DRACULA_INFO},border:{DRACULA_BORDER},prompt:{DRACULA_PROMPT},pointer:{DRACULA_POINTER},marker:{DRACULA_MARKER},spinner:{DRACULA_SPINNER},header:{DRACULA_HEADER}"
    ]

    try:
        result = subprocess.run(
            cmd,
            input="\n".join(options),
            text=True,
            capture_output=True,
            check=True
        )
        selection = result.stdout.strip()
        return selection or None
    except (subprocess.CalledProcessError, FileNotFoundError, PermissionError):
        return None


def run_fzf_multi(options, prompt="Select options (TAB to toggle):"):
    """Run fzf with multi-selection using Dracula theme."""
    if not options:
        return []

    # Build fzf command with Dracula colors and multi-select
    cmd = [
        "fzf",
        "--multi",
        "--prompt", prompt,
        "--color",
        f"bg:{DRACULA_BG},fg:{DRACULA_FG},bg+:{DRACULA_BG_HIGHLIGHT},fg+:{DRACULA_FG_HIGHLIGHT},info:{DRACULA_INFO},border:{DRACULA_BORDER},prompt:{DRACULA_PROMPT},pointer:{DRACULA_POINTER},marker:{DRACULA_MARKER},spinner:{DRACULA_SPINNER},header:{DRACULA_HEADER}"
    ]

    try:
        result = subprocess.run(
            cmd,
            input="\n".join(options),
            text=True,
            capture_output=True,
            check=True
        )
        return result.stdout.strip().split('\n') if result.stdout.strip() else []
    except (subprocess.CalledProcessError, FileNotFoundError, PermissionError):
        return []



def interactive_menu():
    """Interactive menu using fzf for command selection."""
    command_map = {
        "Show Host Information": "host-info",
        "Manage Hosts": "host",
        "Build Dotfiles": "build",
        "Manage Symlinks": "symlinks",
        "Rsync Operations": "rsync",
        "Git Operations": "git",
        "Prune Backup Files": "prune",
        "Zsh / Zinit": "zsh",
    }
    selected_display = run_fzf(list(command_map.keys()), "Select a command: ")
    if not selected_display:
        return ["--help"]

    selected_command = command_map[selected_display]
    args = [selected_command]

    if selected_command == "build":
        build_sub_map = {"Show Build Information": "info", "Run Build Process": "run"}
        selected_display_sub = run_fzf(list(build_sub_map.keys()), "Select build action: ")
        if not selected_display_sub:
            return ["--help"]
        selected_sub = build_sub_map[selected_display_sub]
        args.append(selected_sub)

        if selected_sub == "run":
            flag_map = {
                "Verbose Output": "-v",
                "Quiet Mode": "-q",
                "Dry Run (no changes)": "--dry-run",
                "Force Update": "-u",
                "Delete Existing Configs": "-D",
            }
            for display_flag in run_fzf_multi(list(flag_map.keys()), "Toggle build options (TAB to select): "):
                args.append(flag_map[display_flag])

    elif selected_command == "host":
        host_sub_map = {
            "List Hosts": "list",
            "Show Host": "show",
            "Add Host": "add",
            "Remove Host": "remove",
            "Edit Hosts File": "edit",
        }
        selected_display_sub = run_fzf(list(host_sub_map.keys()), "Select host action: ")
        if not selected_display_sub:
            return ["--help"]
        selected_sub = host_sub_map[selected_display_sub]
        args.append(selected_sub)

        if selected_sub in {"show", "remove", "edit"}:
            host_name = run_fzf(get_hosts(), "Select host: ")
            if host_name:
                args.append(host_name)
        elif selected_sub == "add":
            host_name = input("Enter host name: ").strip()
            user = input("Enter remote user: ").strip()
            ip = input("Enter host IP: ").strip()
            home = input("Enter host home: ").strip()
            if host_name and user and ip and home:
                args.extend([host_name, "--user", user, "--ip", ip, "--home", home])

    elif selected_command == "symlinks":
        symlinks_sub_map = {"Show Symlinks Information": "info", "Create Symlinks": "create"}
        selected_display_sub = run_fzf(list(symlinks_sub_map.keys()), "Select symlinks action: ")
        if not selected_display_sub:
            return ["--help"]
        selected_sub = symlinks_sub_map[selected_display_sub]
        args.append(selected_sub)

        if selected_sub == "create":
            args.extend(_prompt_host_selection(include_all=True))
            flag_map = {
                "Dry Run (no changes)": "-d",
                "Verbose Output": "-v",
                "Quiet Mode": "-q",
                "Force Replace Unmanaged Targets": "-f",
            }
            for display_flag in run_fzf_multi(list(flag_map.keys()), "Toggle symlinks options (TAB to select): "):
                args.append(flag_map[display_flag])

    elif selected_command == "rsync":
        rsync_sub_map = {"Sync Dotfiles": "sync", "Execute Command": "exec"}
        selected_display_sub = run_fzf(list(rsync_sub_map.keys()), "Select rsync action: ")
        if not selected_display_sub:
            return ["--help"]
        selected_sub = rsync_sub_map[selected_display_sub]
        args.append(selected_sub)
        args.extend(_prompt_host_selection(include_all=True))
        flag_map = {"Dry Run (no changes)": "-d", "Verbose Output": "-v"}
        for display_flag in run_fzf_multi(list(flag_map.keys()), "Toggle rsync options (TAB to select): "):
            args.append(flag_map[display_flag])
        if selected_sub == "exec":
            command = input("Enter command to execute: ").strip()
            if command:
                args.extend(["-c", command])
            else:
                console.print("[yellow]No command entered, skipping exec.[/yellow]")

    elif selected_command == "git":
        git_sub_map = {
            "Push Changes": "push",
            "Pull Changes": "pull",
            "Check Status": "status",
            "Resolve Conflicts": "resolve",
        }
        selected_display_sub = run_fzf(list(git_sub_map.keys()), "Select git action: ")
        if not selected_display_sub:
            return ["--help"]
        selected_sub = git_sub_map[selected_display_sub]
        args.append(selected_sub)
        if selected_sub == "push":
            flag_map = {"Dry Run (no changes)": "-d", "Verbose Output": "-v", "Auto-add files": "--auto-add"}
        elif selected_sub == "pull":
            flag_map = {"Dry Run (no changes)": "-d", "Verbose Output": "-v", "Pull from all hosts": "-a"}
        else:
            flag_map = {"Dry Run (no changes)": "-d", "Verbose Output": "-v"}
        for display_flag in run_fzf_multi(list(flag_map.keys()), "Toggle git options (TAB to select): "):
            args.append(flag_map[display_flag])

    elif selected_command == "prune":
        flag_map = {"Verbose Output": "-v", "Quiet Mode": "-q"}
        for display_flag in run_fzf_multi(list(flag_map.keys()), "Toggle prune options (TAB to select): "):
            args.append(flag_map[display_flag])

    elif selected_command == "zsh":
        zsh_sub_map = {
            "Render Generated Files": ["render"],
            "Run Doctor": ["doctor"],
            "Show Source Order": ["source-order"],
            "Hook Status": ["hook", "status"],
            "Install Hook": ["hook", "install"],
            "Remove Hook": ["hook", "remove"],
            "Completion Script": ["completion", "script"],
            "Install Completion": ["completion", "install"],
            "Completion Doctor": ["completion", "doctor"],
            "List Plugins": ["plugins", "list"],
            "Toggle Plugin": ["plugins", "toggle"],
            "Enable Plugin": ["plugins", "enable"],
            "Disable Plugin": ["plugins", "disable"],
            "Add Plugin": ["plugins", "add"],
            "Remove Plugin": ["plugins", "remove"],
            "Move Plugin": ["plugins", "move"],
            "List Groups": ["groups", "list"],
            "Toggle Group": ["groups", "toggle"],
            "Enable Group": ["groups", "enable"],
            "Disable Group": ["groups", "disable"],
            "Add Group": ["groups", "add"],
            "Remove Group": ["groups", "remove"],
            "Rename Group": ["groups", "rename"],
        }
        selected_display_sub = run_fzf(list(zsh_sub_map.keys()), "Select zsh action: ")
        if not selected_display_sub:
            return ["--help"]
        args.extend(zsh_sub_map[selected_display_sub])

        if args[1] in {"render", "doctor", "source-order"} or (args[1] == "completion" and args[2] == "doctor"):
            args.extend(_prompt_host_selection(include_all=False))

        if args[1] == "plugins":
            if args[2] in {"list"}:
                args.extend(_prompt_host_selection(include_all=False))
            elif args[2] in {"toggle", "enable", "disable", "remove"}:
                rows = plugin_rows()
                options = [row["plugin"] for row in rows if row.get("plugin")]
                selected_plugin = run_fzf(options, "Select plugin: ")
                if selected_plugin:
                    args.append(selected_plugin)
            elif args[2] == "add":
                selected_group = run_fzf([row["group"] for row in group_rows()], "Select target group: ")
                selected_plugin = input("Enter plugin name: ").strip()
                if selected_group and selected_plugin:
                    args.extend([selected_plugin, "-g", selected_group])
            elif args[2] == "move":
                rows = plugin_rows()
                selected_plugin = run_fzf([row["plugin"] for row in rows if row.get("plugin")], "Select plugin: ")
                selected_group = run_fzf([row["group"] for row in group_rows()], "Select destination group: ")
                if selected_plugin and selected_group:
                    args.extend([selected_plugin, selected_group])

        if args[1] == "groups":
            if args[2] == "list":
                args.extend(_prompt_host_selection(include_all=False))
            elif args[2] in {"toggle", "enable", "disable", "remove"}:
                rows = group_rows()
                selected_group = run_fzf([row["group"] for row in rows if row.get("group")], "Select group: ")
                if selected_group:
                    args.append(selected_group)
            elif args[2] == "add":
                new_group = input("Enter new group name: ").strip()
                if new_group:
                    args.append(new_group)
            elif args[2] == "rename":
                rows = group_rows()
                selected_group = run_fzf([row["group"] for row in rows if row.get("group")], "Select group to rename: ")
                new_group = input("Enter new group name: ").strip()
                if selected_group and new_group:
                    args.extend([selected_group, new_group])

    return args


def main():
    # If no arguments provided, use interactive menu
    if len(sys.argv) == 1:
        interactive_args = interactive_menu()
        if interactive_args == ["--help"]:
            parser = argparse.ArgumentParser(description="Dotfile Build System CLI")
            parser.print_help()
            return
        sys.argv.extend(interactive_args)

    parser = argparse.ArgumentParser(description="Dotfile Build System CLI")
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # Host-info subcommand
    host_info_parser = subparsers.add_parser("host-info", help="Show current hostname, host folder, and metadata from hosts.yaml")
    host_parser = subparsers.add_parser("host", help="Manage host registrations and scaffolds")
    host_subparsers = host_parser.add_subparsers(dest="host_command", help="Host commands")
    host_subparsers.add_parser("list", help="List registered hosts")

    host_show_parser = host_subparsers.add_parser("show", help="Show host metadata")
    host_show_parser.add_argument("host", nargs="?", help="Host to inspect (default: current host)")

    host_add_parser = host_subparsers.add_parser("add", help="Register a host and create the standard scaffold")
    host_add_parser.add_argument("host", help="Host name to register")
    host_add_parser.add_argument("--user", required=True, help="Remote username")
    host_add_parser.add_argument("--ip", required=True, help="Host IP address")
    host_add_parser.add_argument("--home", required=True, help="Remote home directory")
    host_add_parser.add_argument("--port", type=int, default=22, help="SSH port")
    host_add_parser.add_argument("--kind", help="Optional host kind")
    host_add_parser.add_argument("--ssh-host", dest="ssh_host", help="Optional SSH host override")
    host_add_parser.add_argument("--chroot-path", dest="chroot_path", help="Optional chroot path")
    host_add_parser.add_argument("--wake-method", dest="wake_method", help="Optional wake method")
    host_add_parser.add_argument("--wake-port", dest="wake_port", type=int, help="Optional wake port")
    host_add_parser.add_argument("--disabled", action="store_true", help="Register the host as disabled")
    host_add_parser.add_argument("--update", action="store_true", help="Update an existing host instead of failing")
    host_add_parser.add_argument("--force", action="store_true", help="Overwrite scaffold files when they already exist")
    host_add_parser.add_argument("-d", "--dry-run", action="store_true", help="Print what would change without writing")
    host_add_parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")

    host_remove_parser = host_subparsers.add_parser("remove", help="Remove a host registration")
    host_remove_parser.add_argument("host", help="Host name to remove")

    host_edit_parser = host_subparsers.add_parser("edit", help="Open hosts.yaml in $EDITOR")
    host_edit_parser.add_argument("host", nargs="?", help="Optional host name to validate before opening")

    prune_parser = subparsers.add_parser("prune", help="Delete *.bak migration/backup files under DOTFILES")
    prune_parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")
    prune_parser.add_argument("-q", "--quiet", action="store_true", help="No output at all")



    zsh_parser = subparsers.add_parser("zsh", help="Zsh/Zinit helper commands")
    zsh_subparsers = zsh_parser.add_subparsers(dest="zsh_command", help="Zsh subcommands")

    zsh_render_parser = zsh_subparsers.add_parser("render", help="Render zsh and zinit generated files")
    zsh_render_parser.add_argument("-H", "--host", help="Specific host to render for (default: current host)")
    zsh_render_parser.add_argument("-d", "--dry-run", action="store_true", help="Print what would be written without writing")
    zsh_render_parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")

    zsh_doctor_parser = zsh_subparsers.add_parser("doctor", help="Validate zsh/zinit setup")
    zsh_doctor_parser.add_argument("-H", "--host", help="Specific host to inspect (default: current host)")

    zsh_order_parser = zsh_subparsers.add_parser("source-order", help="Show final zsh source order")
    zsh_order_parser.add_argument("-H", "--host", help="Specific host to inspect (default: current host)")

    zsh_hook_parser = zsh_subparsers.add_parser("hook", help="Manage the dotcli hook in ~/.zshrc")
    zsh_hook_subparsers = zsh_hook_parser.add_subparsers(dest="zsh_hook_command", help="Hook commands")
    zsh_hook_subparsers.add_parser("status", help="Show hook status")
    zsh_hook_subparsers.add_parser("install", help="Install or update the managed hook")
    zsh_hook_subparsers.add_parser("remove", help="Remove the managed hook")

    zsh_completion_parser = zsh_subparsers.add_parser("completion", help="dotcli zsh completion helpers")
    zsh_completion_subparsers = zsh_completion_parser.add_subparsers(dest="zsh_completion_command", help="Completion commands")
    zsh_completion_subparsers.add_parser("script", help="Print zsh completion script")
    zsh_completion_subparsers.add_parser("install", help="Install zsh completion file into the default site-functions directory")
    zsh_completion_doctor = zsh_completion_subparsers.add_parser("doctor", help="Diagnose why zsh completion is not working")
    zsh_completion_doctor.add_argument("-H", "--host", help="Specific host to inspect (default: current host)")
    zsh_completion_candidates = zsh_completion_subparsers.add_parser("candidates", help=argparse.SUPPRESS)
    zsh_completion_candidates.add_argument("context", help=argparse.SUPPRESS)
    zsh_completion_candidates.add_argument("query", nargs="?", help=argparse.SUPPRESS)

    zsh_plugins_parser = zsh_subparsers.add_parser("plugins", help="Manage zinit plugins")
    zsh_plugins_subparsers = zsh_plugins_parser.add_subparsers(dest="zsh_plugins_command", help="Plugin commands")

    zsh_plugins_list = zsh_plugins_subparsers.add_parser("list", help="List configured plugins")
    zsh_plugins_list.add_argument("-H", "--host", help="Specific host to inspect")

    for plugin_command in ("enable", "disable", "toggle", "remove"):
        plugin_parser = zsh_plugins_subparsers.add_parser(plugin_command, help=f"{plugin_command.title()} a plugin")
        plugin_parser.add_argument("plugin", help="Plugin name to change")
        plugin_parser.add_argument("-g", "--group", help="Plugin group for disambiguation")
        plugin_parser.add_argument("-H", "--host", help="Apply the change for a specific host via exclude_hosts")

    zsh_plugins_add = zsh_plugins_subparsers.add_parser("add", help="Add a plugin")
    zsh_plugins_add.add_argument("plugin", help="Plugin name to add")
    zsh_plugins_add.add_argument("-g", "--group", required=True, help="Destination plugin group")
    zsh_plugins_add.add_argument("--phase", help="Plugin phase override")
    zsh_plugins_add.add_argument("-H", "--host", help="Limit plugin to a specific host via only_hosts")

    zsh_plugins_move = zsh_plugins_subparsers.add_parser("move", help="Move a plugin to another group")
    zsh_plugins_move.add_argument("plugin", help="Plugin name to move")
    zsh_plugins_move.add_argument("destination_group", help="Destination group name")
    zsh_plugins_move.add_argument("-g", "--group", help="Source group for disambiguation")

    zsh_groups_parser = zsh_subparsers.add_parser("groups", help="Manage plugin groups")
    zsh_groups_subparsers = zsh_groups_parser.add_subparsers(dest="zsh_groups_command", help="Group commands")

    zsh_groups_list = zsh_groups_subparsers.add_parser("list", help="List configured groups")
    zsh_groups_list.add_argument("-H", "--host", help="Specific host to inspect")

    for group_command in ("enable", "disable", "toggle", "remove"):
        group_parser = zsh_groups_subparsers.add_parser(group_command, help=f"{group_command.title()} a group")
        group_parser.add_argument("group", help="Group name to change")
        group_parser.add_argument("-H", "--host", help="Apply the toggle for a specific host via exclude_hosts")

    zsh_groups_add = zsh_groups_subparsers.add_parser("add", help="Add a group")
    zsh_groups_add.add_argument("group", help="Group name to add")
    zsh_groups_add.add_argument("--phase", help="Default phase for group plugins")
    zsh_groups_add.add_argument("--description", help="Optional group description")

    zsh_groups_rename = zsh_groups_subparsers.add_parser("rename", help="Rename a group")
    zsh_groups_rename.add_argument("group", help="Current group name")
    zsh_groups_rename.add_argument("new_name", help="New group name")


    # Build subcommand
    build_parser = subparsers.add_parser("build", help="Build dotfiles")
    build_parser.add_argument(
        "-q", "--quiet",
        action="store_true",
        help="No output at all"
    )
    build_subparsers = build_parser.add_subparsers(dest="build_command", help="Build subcommands")

    # Build info subcommand
    build_info_parser = build_subparsers.add_parser("info", help="Show current mapped key-value pairs in the config and their status")

    # Build main command
    build_main_parser = build_subparsers.add_parser("run", help="Run the build process")
    build_main_parser.add_argument(
        "-v", "--verbose", "-V",
        action="store_true",
        help="Verbose output"
    )
    build_main_parser.add_argument(
        "-q", "--quiet",
        action="store_true",
        help="No output at all"
    )
    build_main_parser.add_argument(
        "-d", "--dry-run",
        action="store_true",
        help="Print what would be done without doing it"
    )

    build_main_parser.add_argument(
        "-u", "--update",
        action="store_true",
        help="Rebuild everything without change detection"
    )
    build_main_parser.add_argument(
        "-D", "--delete",
        action="store_true",
        help="Delete existing generated config files before building"
    )


    # Symlinks subcommand
    symlinks_parser = subparsers.add_parser("symlinks", help="Create symlinks from config")
    symlinks_subparsers = symlinks_parser.add_subparsers(dest="symlinks_command", help="Symlinks subcommands")

    # Symlinks info subcommand
    symlinks_info_parser = symlinks_subparsers.add_parser("info", help="Show current created symlinks and their status")

    # Symlinks create subcommand
    symlinks_create_parser = symlinks_subparsers.add_parser("create", help="Create symlinks")
    symlinks_create_parser.add_argument(
        "-H", "--host",
        help="Specific host to create symlinks for (default: current host)"
    )
    symlinks_create_parser.add_argument(
        "-a", "--all",
        action="store_true",
        help="Create symlinks for all hosts"
    )
    symlinks_create_parser.add_argument(
        "-d", "--dry-run",
        action="store_true",
        help="Print what would be done without doing it"
    )
    symlinks_create_parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Verbose output showing source and target paths"
    )
    symlinks_create_parser.add_argument(
        "-q", "--quiet",
        action="store_true",
        help="No output at all"
    )
    symlinks_create_parser.add_argument(
        "-f", "--force",
        action="store_true",
        help="Back up and replace unmanaged existing targets"
    )

    # Rsync subcommand
    rsync_parser = subparsers.add_parser("rsync", help="Rsync operations for syncing dotfiles and executing commands on hosts")
    rsync_subparsers = rsync_parser.add_subparsers(dest="rsync_command", help="Rsync subcommands")

    # Rsync sync subcommand
    rsync_sync_parser = rsync_subparsers.add_parser("sync", help="Sync dotfiles to remote hosts")
    rsync_sync_parser.add_argument(
        "-H", "--host",
        help="Specific host to sync to (default: current host)"
    )
    rsync_sync_parser.add_argument(
        "-a", "--all",
        action="store_true",
        help="Sync to all hosts"
    )
    rsync_sync_parser.add_argument(
        "-d", "--dry-run",
        action="store_true",
        help="Print what would be done without doing it"
    )
    rsync_sync_parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Verbose output"
    )

    # Rsync exec subcommand
    rsync_exec_parser = rsync_subparsers.add_parser("exec", help="Execute command on remote hosts")
    rsync_exec_parser.add_argument(
        "-H", "--host",
        help="Specific host to execute on (default: current host)"
    )
    rsync_exec_parser.add_argument(
        "-a", "--all",
        action="store_true",
        help="Execute on all hosts"
    )
    rsync_exec_parser.add_argument(
        "-c", "--command",
        required=True,
        help="Command to execute on the host"
    )
    rsync_exec_parser.add_argument(
        "-d", "--dry-run",
        action="store_true",
        help="Print what would be done without doing it"
    )
    rsync_exec_parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Verbose output"
    )

    # Git subcommand
    git_parser = subparsers.add_parser("git", help="Git operations for pushing and pulling the repo")
    git_subparsers = git_parser.add_subparsers(dest="git_command", help="Git subcommands")

    # Git push subcommand
    git_push_parser = git_subparsers.add_parser("push", help="Push changes to the remote git repository")
    git_push_parser.add_argument(
        "-d", "--dry-run",
        action="store_true",
        help="Print what would be done without doing it"
    )
    git_push_parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Verbose output"
    )

    # Git pull subcommand
    git_pull_parser = git_subparsers.add_parser("pull", help="Pull changes from the remote git repository")
    git_pull_parser.add_argument(
        "-a", "--all",
        action="store_true",
        help="Pull from all enabled non-chroot hosts before local pull"
    )
    git_pull_parser.add_argument(
        "-d", "--dry-run",
        action="store_true",
        help="Print what would be done without doing it"
    )
    git_pull_parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Verbose output"
    )

    # Git status subcommand
    git_status_parser = git_subparsers.add_parser("status", help="Check git status and discrepancies between local and remote")
    git_status_parser.add_argument(
        "-d", "--dry-run",
        action="store_true",
        help="Print what would be done without doing it"
    )
    git_status_parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Verbose output"
    )

    # Git resolve subcommand
    git_resolve_parser = git_subparsers.add_parser("resolve", help="Resolve merge conflicts by accepting incoming changes")
    git_resolve_parser.add_argument(
        "-d", "--dry-run",
        action="store_true",
        help="Print what would be done without doing it"
    )
    git_resolve_parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Verbose output"
    )

    args = parser.parse_args()
    console = Console()

    if args.command == "host-info":
        console = Console()
        current_host = get_host()
        dotfiles_dir = DOTFILES_DIR
        host_folder = dotfiles_dir / current_host

        table = Table(title="Host Information")
        table.add_column("Property", style="bold")
        table.add_column("Value")

        table.add_row("Current Hostname", current_host)
        table.add_row("Host Folder", str(host_folder))

        # Load metadata from hosts.yaml
        hosts_yaml_path = Path(hosts_file())
        if hosts_yaml_path.exists():
            try:
                all_metadata = load_yaml_with_legacy_migration(hosts_yaml_path, legacy_hosts_files())
                metadata = all_metadata.get(current_host, {})
                if metadata:
                    for key, value in metadata.items():
                        table.add_row(f"Metadata: {key}", str(value))
                else:
                    table.add_row("Metadata", "No metadata found for this host")
            except Exception:
                table.add_row("Metadata", "Error reading hosts.yaml")
        else:
            table.add_row("Metadata", "hosts.yaml not found")

        console.print(table)
        return

    elif args.command == "host":
        sub = getattr(args, "host_command", None)
        hosts_path, hosts_data = _load_hosts_manifest()
        if sub == "list":
            table = Table(title="Registered Hosts")
            table.add_column("Host", style="bold")
            table.add_column("Enabled")
            table.add_column("User")
            table.add_column("IP")
            table.add_column("Port")
            table.add_column("Home")
            for host_name, metadata in sorted(hosts_data.items()):
                if not isinstance(metadata, dict):
                    continue
                table.add_row(
                    host_name,
                    "yes" if metadata.get("enabled", True) else "no",
                    str(metadata.get("user", "")),
                    str(metadata.get("ip", "")),
                    str(metadata.get("port", "")),
                    str(metadata.get("home", "")),
                )
            console.print(table)
            return
        if sub == "show":
            host_name = args.host or get_host()
            metadata = hosts_data.get(host_name)
            if not isinstance(metadata, dict):
                console.print(f"[red]Host not found:[/red] {host_name}")
                raise SystemExit(1)
            table = Table(title=f"Host Metadata: {host_name}")
            table.add_column("Field", style="bold")
            table.add_column("Value")
            for key, value in metadata.items():
                table.add_row(str(key), str(value))
            console.print(table)
            return
        if sub == "add":
            host_name = args.host
            exists = isinstance(hosts_data.get(host_name), dict)
            if exists and not (args.update or args.force):
                console.print(f"[red]Host already exists:[/red] {host_name}. Use --update or --force.")
                raise SystemExit(1)
            config_path, config_data = _load_dotclirc_manifest()
            hosts_data[host_name] = _host_metadata_from_args(args)
            _ensure_dotclirc_host_block(config_data, host_name)
            validate_hosts_config(hosts_data, hosts_path)
            validate_dotclirc_config(config_data, config_path)
            scaffold_result = _write_host_scaffold(
                host_name,
                force=bool(getattr(args, "force", False)),
                dry_run=bool(getattr(args, "dry_run", False)),
            )
            if getattr(args, "dry_run", False):
                console.print(f"[green]Would register host[/green] {host_name} in {hosts_path}")
                console.print(f"[green]Would update[/green] {config_path} with the minimal host block")
                _print_host_scaffold_result(scaffold_result, dry_run=True)
                return
            dump_yaml(hosts_path, hosts_data)
            dump_yaml(config_path, config_data)
            console.print(f"[green]Registered host[/green] {host_name}")
            if getattr(args, "verbose", False):
                console.print(f"[cyan]Updated[/cyan] {hosts_path}")
                console.print(f"[cyan]Updated[/cyan] {config_path}")
            _print_host_scaffold_result(scaffold_result, dry_run=False)
            return
        if sub == "remove":
            host_name = args.host
            if host_name not in hosts_data:
                console.print(f"[red]Host not found:[/red] {host_name}")
                raise SystemExit(1)
            config_path, config_data = _load_dotclirc_manifest()
            hosts_data.pop(host_name, None)
            host_entries = config_data.get("hosts", {}) or {}
            if isinstance(host_entries, dict):
                host_entries.pop(host_name, None)
            validate_hosts_config(hosts_data, hosts_path)
            validate_dotclirc_config(config_data, config_path)
            dump_yaml(hosts_path, hosts_data)
            dump_yaml(config_path, config_data)
            console.print(f"[green]Removed host registration[/green] {host_name}")
            host_dir = DOTFILES_DIR / host_name
            if host_dir.exists():
                console.print(f"[yellow]Scaffold left intact[/yellow] {host_dir}")
            return
        if sub == "edit":
            host_name = getattr(args, "host", None)
            if host_name and host_name not in hosts_data:
                console.print(f"[red]Host not found:[/red] {host_name}")
                raise SystemExit(1)
            _open_in_editor(hosts_path)
            return

    elif args.command == "build":
        if getattr(args, "build_command", None) == "info":
            console = Console()
            current_host = get_host()

            config_path = Path(config_file())
            if config_path.exists():
                try:
                    config = load_yaml_with_legacy_migration(config_path, legacy_config_files())
                    common_files = config.get("common", {})
                    host_files = config.get("hosts", {}).get(current_host, {})
                    if isinstance(host_files, dict) and "files" in host_files:
                        host_files = host_files.get("files", {})

                    table = Table(title="Config Information")
                    table.add_column("Type", style="bold")
                    table.add_column("File")
                    table.add_column("Target")
                    table.add_column("Status")

                    for rel_path, item in common_files.items():
                        target = item.get("target", "N/A") if isinstance(item, dict) else item
                        status = "Configured" if target != "N/A" else "Unconfigured"
                        table.add_row("Common", rel_path, str(target), status)

                    for rel_path, item in host_files.items():
                        target = item.get("target", "N/A") if isinstance(item, dict) else item
                        status = "Configured" if target != "N/A" else "Unconfigured"
                        table.add_row("Host", rel_path, str(target), status)

                    console.print(table)
                except Exception as exc:
                    console.print(f"[red]{format_config_error(exc, config_path)}[/red]")
            else:
                console.print("dotclirc.yaml not found")
            return
        elif getattr(args, "build_command", None) == "run" or getattr(args, "build_command", None) is None:
            if not hasattr(args, "quiet") or args.quiet is None:
                args.quiet = getattr(args, "quiet", False)
            build_main(args)
        else:
            build_parser.print_help()

    elif args.command == "symlinks":
        if getattr(args, 'symlinks_command', None) == "info":
            # Handle symlinks info subcommand
            show_symlinks_info()
            return
        elif getattr(args, 'symlinks_command', None) == "create":
            # Call the symlinks function
            kwargs = {
                "host": getattr(args, "host", None),
                "all_hosts": getattr(args, "all", False),
                "dry_run": getattr(args, "dry_run", False),
                "verbose": getattr(args, "verbose", False),
                "quiet": getattr(args, "quiet", False),
            }
            if getattr(args, "force", False):
                kwargs["force"] = True
            create_symlinks(**kwargs)
        else:
            symlinks_parser.print_help()

    elif args.command == "zsh":
        host_name = getattr(args, "host", None) or get_host()
        if getattr(args, "zsh_command", None) == "render":
            outputs = render_zsh(host_name, dry_run=getattr(args, "dry_run", False))
            if getattr(args, "dry_run", False) or getattr(args, "verbose", False):
                for name, content in outputs.items():
                    console.print(f"[cyan]{name}[/cyan]")
                    console.print(content)
            return
        elif getattr(args, "zsh_command", None) == "doctor":
            issues = zsh_doctor(host_name)
            if not issues:
                console.print("[green]zsh/zinit checks passed[/green]")
            else:
                for issue in issues:
                    console.print(f"[yellow]{issue}[/yellow]")
            return
        elif getattr(args, "zsh_command", None) == "source-order":
            table = Table(title=f"Zsh Source Order ({host_name})")
            table.add_column("Phase")
            table.add_column("Type")
            table.add_column("Name")
            table.add_column("Group")
            for item in source_order(host_name):
                table.add_row(item.get("phase", ""), item.get("category", ""), item.get("logical_name", ""), item.get("group", ""))
            console.print(table)
            return
        elif getattr(args, "zsh_command", None) == "hook":
            sub = getattr(args, "zsh_hook_command", None)
            if sub == "status":
                status = hook_status()
                console.print(f"[cyan]{status['status']}[/cyan] {status['path']}")
                return
            if sub == "install":
                status = install_hook()
                console.print(f"[green]{status['status']}[/green] {status['path']}")
                return
            if sub == "remove":
                status = remove_hook()
                console.print(f"[green]{status['status']}[/green] {status['path']}")
                return
        elif getattr(args, "zsh_command", None) == "completion":
            sub = getattr(args, "zsh_completion_command", None)
            if sub == "script":
                console.print(completion_script(), end="")
                return
            if sub == "install":
                status = completion_install()
                console.print(f"[green]{status['status']}[/green] {status['path']}")
                return
            if sub == "candidates":
                for item in completion_candidates(args.context, getattr(args, "query", None)):
                    console.print(item)
                return
            if sub == "doctor":
                issues = completion_doctor(host_name)
                if not issues:
                    console.print("[green]zsh completion checks passed[/green]")
                else:
                    for issue in issues:
                        console.print(f"[yellow]{issue}[/yellow]")
                return
        elif getattr(args, "zsh_command", None) == "plugins":
            sub = getattr(args, "zsh_plugins_command", None)
            if sub == "list":
                table = Table(title="Zsh Plugins")
                table.add_column("Group")
                table.add_column("Plugin")
                table.add_column("Enabled")
                table.add_column("Phase")
                table.add_column("Active")
                for row in plugin_rows(getattr(args, "host", None)):
                    table.add_row(row["group"], str(row["plugin"]), "on" if row["enabled"] else "off", row["phase"], "yes" if row["active_for_host"] else "no")
                console.print(table)
                return
            elif sub in {"enable", "disable", "toggle"}:
                if sub == "toggle":
                    result = set_plugin_enabled(args.plugin, toggle=True, group=getattr(args, "group", None), host=getattr(args, "host", None))
                elif sub == "enable":
                    result = set_plugin_enabled(args.plugin, enabled=True, group=getattr(args, "group", None), host=getattr(args, "host", None))
                else:
                    result = set_plugin_enabled(args.plugin, enabled=False, group=getattr(args, "group", None), host=getattr(args, "host", None))
                render_zsh(get_host(), dry_run=False)
                console.print(f"[green]Updated plugin[/green] {result['plugin']} in group {result['group']}")
                return
            elif sub == "add":
                result = add_plugin(args.plugin, group=args.group, phase=getattr(args, "phase", None), host=getattr(args, "host", None))
                render_zsh(get_host(), dry_run=False)
                console.print(f"[green]Added plugin[/green] {result['plugin']} in group {result['group']}")
                return
            elif sub == "remove":
                result = remove_plugin(args.plugin, group=getattr(args, "group", None))
                render_zsh(get_host(), dry_run=False)
                console.print(f"[green]Removed plugin[/green] {result['plugin']} from group {result['group']}")
                return
            elif sub == "move":
                result = move_plugin(args.plugin, destination_group=args.destination_group, source_group=getattr(args, "group", None))
                render_zsh(get_host(), dry_run=False)
                console.print(f"[green]Moved plugin[/green] {result['plugin']} from {result['from_group']} to {result['to_group']}")
                return
        elif getattr(args, "zsh_command", None) == "groups":
            sub = getattr(args, "zsh_groups_command", None)
            if sub == "list":
                table = Table(title="Zsh Plugin Groups")
                table.add_column("Group")
                table.add_column("Enabled")
                table.add_column("Phase")
                table.add_column("Plugins")
                table.add_column("Active")
                for row in group_rows(getattr(args, "host", None)):
                    table.add_row(row["group"], "on" if row["enabled"] else "off", row["phase"], str(row["plugin_count"]), "yes" if row["active_for_host"] else "no")
                console.print(table)
                return
            elif sub in {"enable", "disable", "toggle"}:
                if sub == "toggle":
                    result = set_group_enabled(args.group, toggle=True, host=getattr(args, "host", None))
                elif sub == "enable":
                    result = set_group_enabled(args.group, enabled=True, host=getattr(args, "host", None))
                else:
                    result = set_group_enabled(args.group, enabled=False, host=getattr(args, "host", None))
                render_zsh(get_host(), dry_run=False)
                console.print(f"[green]Updated group[/green] {result['group']}")
                return
            elif sub == "add":
                result = add_group(args.group, phase=getattr(args, "phase", None), description=getattr(args, "description", None))
                console.print(f"[green]Added group[/green] {result['group']}")
                return
            elif sub == "remove":
                result = remove_group(args.group)
                render_zsh(get_host(), dry_run=False)
                console.print(f"[green]Removed group[/green] {result['group']}")
                return
            elif sub == "rename":
                result = rename_group(args.group, args.new_name)
                render_zsh(get_host(), dry_run=False)
                console.print(f"[green]Renamed group[/green] {result['group']} -> {result['new_group']}")
                return

        zsh_parser.print_help()
        return


    elif args.command == "prune":
        prune_backups(verbose=getattr(args, 'verbose', False), quiet=getattr(args, 'quiet', False))
        return

    elif args.command == "rsync":
        if getattr(args, 'rsync_command', None) == "sync":
            # Handle rsync sync subcommand
            rsync_sync_main(args)
        elif getattr(args, 'rsync_command', None) == "exec":
            # Handle rsync exec subcommand
            rsync_exec_main(args)
        else:
            rsync_parser.print_help()

    elif args.command == "git":
        if getattr(args, 'git_command', None) == "push":
            # Handle git push subcommand
            git_push_main(args)
        elif getattr(args, 'git_command', None) == "pull":
            # Handle git pull subcommand
            git_pull_main(args)

        elif getattr(args, 'git_command', None) == "resolve":
            # Handle git resolve subcommand
            resolve_conflicts_main(args)
        else:
            git_parser.print_help()
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
