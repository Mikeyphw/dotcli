#!/usr/bin/env python3
"""
CLI tool for dotfile build system.

Provides subcommands for building dotfiles and creating symlinks.
"""

import argparse
import subprocess
import sys
from rich.console import Console
from rich.theme import Theme
from .builder import build_main
from .symlinks import create_symlinks, get_host, get_hosts, show_symlinks_info
from .rsync import rsync_sync_main, rsync_exec_main
from .git import git_push_main, git_pull_main, resolve_conflicts_main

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
        return result.stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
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
    except (subprocess.CalledProcessError, FileNotFoundError):
        return []


def interactive_menu():
    """Interactive menu using fzf for command selection."""
    # Check if fzf is available
    try:
        subprocess.run(["fzf", "--version"], capture_output=True, check=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        console.print("[red]fzf not found. Please install fzf to use the interactive menu.[/red]")
        return ["--help"]

    # Top-level commands with better display names
    command_map = {
        "Show Host Information": "host-info",
        "Build Dotfiles": "build",
        "Manage Symlinks": "symlinks",
        "Rsync Operations": "rsync",
        "Git Operations": "git"
    }
    display_commands = list(command_map.keys())
    selected_display = run_fzf(display_commands, "Select a command: ")
    if not selected_display:
        return ["--help"]

    selected_command = command_map[selected_display]
    args = [selected_command]

    if selected_command == "build":
        # Build subcommands with better names
        build_sub_map = {
            "Show Build Information": "info",
            "Run Build Process": "run"
        }
        display_subs = list(build_sub_map.keys())
        selected_display_sub = run_fzf(display_subs, "Select build action: ")
        if not selected_display_sub:
            return ["--help"]
        selected_sub = build_sub_map[selected_display_sub]
        args.append(selected_sub)

        if selected_sub == "run":
            # Flags for build run with better names
            flag_map = {
                "Verbose Output": "verbose",
                "Quiet Mode": "quiet",
                "Dry Run (no changes)": "dry-run",
                "Force Update": "update",
                "Delete Existing Configs": "delete"
            }
            display_flags = list(flag_map.keys())
            selected_display_flags = run_fzf_multi(display_flags, "Toggle build options (TAB to select): ")
            for display_flag in selected_display_flags:
                flag = flag_map[display_flag]
                if flag == "verbose":
                    args.extend(["-v"])
                elif flag == "quiet":
                    args.extend(["-q"])
                elif flag == "dry-run":
                    args.extend(["--dry-run"])
                elif flag == "update":
                    args.extend(["-u"])
                elif flag == "delete":
                    args.extend(["-D"])

    elif selected_command == "symlinks":
        # Symlinks subcommands with better names
        symlinks_sub_map = {
            "Show Symlinks Information": "info",
            "Create Symlinks": "create"
        }
        display_subs = list(symlinks_sub_map.keys())
        selected_display_sub = run_fzf(display_subs, "Select symlinks action: ")
        if not selected_display_sub:
            return ["--help"]
        selected_sub = symlinks_sub_map[selected_display_sub]
        args.append(selected_sub)

        if selected_sub == "create":
            # Flags for symlinks create with better names
            flag_map = {
                "Specific Host": "host",
                "All Hosts": "all",
                "Dry Run (no changes)": "dry-run",
                "Verbose Output": "verbose",
                "Quiet Mode": "quiet"
            }
            display_flags = list(flag_map.keys())
            selected_display_flags = run_fzf_multi(display_flags, "Toggle symlinks options (TAB to select): ")
            for display_flag in selected_display_flags:
                flag = flag_map[display_flag]
                if flag == "host":
                    hosts = get_hosts()
                    if hosts:
                        selected_host = run_fzf(hosts, "Select host: ")
                        if selected_host:
                            args.extend(["-H", selected_host])
                    else:
                        console.print("[yellow]No hosts available.[/yellow]")
                elif flag == "all":
                    args.extend(["-a"])
                elif flag == "dry-run":
                    args.extend(["-d"])
                elif flag == "verbose":
                    args.extend(["-v"])
                elif flag == "quiet":
                    args.extend(["-q"])

    elif selected_command == "rsync":
        # Rsync subcommands with better names
        rsync_sub_map = {
            "Sync Dotfiles": "sync",
            "Execute Command": "exec"
        }
        display_subs = list(rsync_sub_map.keys())
        selected_display_sub = run_fzf(display_subs, "Select rsync action: ")
        if not selected_display_sub:
            return ["--help"]
        selected_sub = rsync_sub_map[selected_display_sub]
        args.append(selected_sub)

        if selected_sub == "sync":
            # Flags for rsync sync with better names
            flag_map = {
                "Specific Host": "host",
                "All Hosts": "all",
                "Dry Run (no changes)": "dry-run",
                "Verbose Output": "verbose"
            }
            display_flags = list(flag_map.keys())
            selected_display_flags = run_fzf_multi(display_flags, "Toggle sync options (TAB to select): ")
            for display_flag in selected_display_flags:
                flag = flag_map[display_flag]
                if flag == "host":
                    hosts = get_hosts()
                    if hosts:
                        selected_host = run_fzf(hosts, "Select host: ")
                        if selected_host:
                            args.extend(["-H", selected_host])
                    else:
                        print("No hosts available.")
                elif flag == "all":
                    args.extend(["-a"])
                elif flag == "dry-run":
                    args.extend(["-d"])
                elif flag == "verbose":
                    args.extend(["-v"])

        elif selected_sub == "exec":
            # For exec, we need a command, but for simplicity, skip input here
            flag_map = {
                "Specific Host": "host",
                "All Hosts": "all",
                "Dry Run (no changes)": "dry-run",
                "Verbose Output": "verbose"
            }
            display_flags = list(flag_map.keys())
            selected_display_flags = run_fzf_multi(display_flags, "Toggle exec options (TAB to select): ")
            for display_flag in selected_display_flags:
                flag = flag_map[display_flag]
                if flag == "host":
                    hosts = get_hosts()
                    if hosts:
                        selected_host = run_fzf(hosts, "Select host: ")
                        if selected_host:
                            args.extend(["-H", selected_host])
                    else:
                        console.print("[yellow]No hosts available.[/yellow]")
                elif flag == "all":
                    args.extend(["-a"])
                elif flag == "dry-run":
                    args.extend(["-d"])
                elif flag == "verbose":
                    args.extend(["-v"])
            command = input("Enter command to execute: ").strip()
            if command:
                args.extend(["-c", command])
            else:
                console.print("[yellow]No command entered, skipping exec.[/yellow]")

    elif selected_command == "git":
        # Git subcommands with better names
        git_sub_map = {
            "Push Changes": "push",
            "Pull Changes": "pull",
            "Check Status": "status",
            "Resolve Conflicts": "resolve"
        }
        display_subs = list(git_sub_map.keys())
        selected_display_sub = run_fzf(display_subs, "Select git action: ")
        if not selected_display_sub:
            return ["--help"]
        selected_sub = git_sub_map[selected_display_sub]
        args.append(selected_sub)

        # Flags based on selected subcommand
        if selected_sub == "push":
            flag_map = {
                "Dry Run (no changes)": "dry-run",
                "Verbose Output": "verbose",
                "Auto-add files": "auto-add"
            }
        elif selected_sub == "pull":
            flag_map = {
                "Dry Run (no changes)": "dry-run",
                "Verbose Output": "verbose",
                "Pull from all hosts": "all"
            }
        elif selected_sub == "status":
            flag_map = {
                "Dry Run (no changes)": "dry-run",
                "Verbose Output": "verbose"
            }
        elif selected_sub == "resolve":
            flag_map = {
                "Dry Run (no changes)": "dry-run",
                "Verbose Output": "verbose"
            }
        display_flags = list(flag_map.keys())
        selected_display_flags = run_fzf_multi(display_flags, "Toggle git options (TAB to select): ")
        for display_flag in selected_display_flags:
            flag = flag_map[display_flag]
            if flag == "dry-run":
                args.extend(["-d"])
            elif flag == "verbose":
                args.extend(["-v"])
            elif flag == "auto-add":
                args.extend(["-a"])
            elif flag == "all":
                args.extend(["-a"])

    return args


def main():
    # If no arguments provided, use interactive menu
    if len(sys.argv) == 1:
        interactive_args = interactive_menu()
        sys.argv.extend(interactive_args)

    parser = argparse.ArgumentParser(description="Dotfile Build System CLI")
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # Host-info subcommand
    host_info_parser = subparsers.add_parser("host-info", help="Show current hostname, host folder, and metadata from hosts.json")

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
        help="Delete existing mappings.json and dotsyncrc.json before building"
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

    if args.command == "host-info":
        from rich.console import Console
        from rich.table import Table
        from paths import DOTFILES_DIR, hosts_json

        console = Console()
        current_host = get_host()
        dotfiles_dir = DOTFILES_DIR
        host_folder = dotfiles_dir / current_host

        table = Table(title="Host Information")
        table.add_column("Property", style="bold")
        table.add_column("Value")

        table.add_row("Current Hostname", current_host)
        table.add_row("Host Folder", str(host_folder))

        # Load metadata from hosts.json
        hosts_json_path = hosts_json()
        if hosts_json_path.exists():
            try:
                import json
                with open(hosts_json_path, "r") as f:
                    all_metadata = json.load(f)
                    metadata = all_metadata.get(current_host, {})
                    if metadata:
                        for key, value in metadata.items():
                            table.add_row(f"Metadata: {key}", str(value))
                    else:
                        table.add_row("Metadata", "No metadata found for this host")
            except json.JSONDecodeError:
                table.add_row("Metadata", "Error reading hosts.json")
        else:
            table.add_row("Metadata", "hosts.json not found")

        console.print(table)
        return

    elif args.command == "build":
        if getattr(args, 'build_command', None) == "info":
            # Handle build info subcommand
            from rich.console import Console
            from rich.table import Table
            from .paths import config_file
            import json

            console = Console()
            current_host = get_host()

            # Show config
            config_path = config_file()
            if config_path.exists():
                try:
                    with open(config_path, "r") as f:
                        mappings = json.load(f)
                        common_mappings = mappings.get("common", {})
                        host_mappings = mappings.get("hosts", {}).get(current_host, {})

                        table = Table(title="Mappings Information")
                        table.add_column("Type", style="bold")
                        table.add_column("Source")
                        table.add_column("Target")
                        table.add_column("Status")

                        for rel_path, item in common_mappings.items():
                            target = item.get("target", "N/A")
                            status = "Mapped" if target != "N/A" else "Unmapped"
                            table.add_row("Common", rel_path, target, status)

                        for rel_path, item in host_mappings.items():
                            target = item.get("target", "N/A")
                            status = "Mapped" if target != "N/A" else "Unmapped"
                            table.add_row("Host", rel_path, target, status)

                        console.print(table)
                except json.JSONDecodeError:
                    console.print("Error reading mappings.json")
            else:
                console.print("mappings.json not found")

            # Show config
            config_path = config_file()
            if config_path.exists():
                try:
                    with open(config_path, "r") as f:
                        config = json.load(f)
                        common_files = config.get("common", {})
                        host_files = config.get("hosts", {}).get(current_host, {}).get("files", {})

                        table = Table(title="Config Information")
                        table.add_column("Type", style="bold")
                        table.add_column("File")
                        table.add_column("Target")
                        table.add_column("Status")

                        for rel_path, item in common_files.items():
                            target = item.get("target", "N/A") if isinstance(item, dict) else item
                            status = "Configured" if target != "N/A" else "Unconfigured"
                            table.add_row("Common", rel_path, target, status)

                        for rel_path, item in host_files.items():
                            target = item.get("target", "N/A") if isinstance(item, dict) else item
                            status = "Configured" if target != "N/A" else "Unconfigured"
                            table.add_row("Host", rel_path, target, status)

                        console.print(table)
                except json.JSONDecodeError:
                    console.print("Error reading dotsyncrc.json")
            else:
                console.print("dotsyncrc.json not found")
            return
        elif getattr(args, 'build_command', None) == "run" or getattr(args, 'build_command', None) is None:
            # Call the build function
            # Merge quiet flag from parent parser if not set in subparser
            if not hasattr(args, 'quiet') or args.quiet is None:
                args.quiet = getattr(args, 'quiet', False)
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
            create_symlinks(
                host=getattr(args, 'host', None),
                all_hosts=getattr(args, 'all', False),
                dry_run=getattr(args, 'dry_run', False),
                verbose=getattr(args, 'verbose', False),
                quiet=getattr(args, 'quiet', False)
            )
        else:
            symlinks_parser.print_help()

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
