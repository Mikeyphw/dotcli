#!/usr/bin/env python3
"""
CLI tool for dotfile build system.

Provides subcommands for building dotfiles and creating symlinks.
"""

import argparse
import subprocess
import sys
from .builder import build_main
from .symlinks import create_symlinks, get_host, get_hosts, show_symlinks_info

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
        print("fzf not found. Please install fzf to use the interactive menu.")
        return ["--help"]

    # Top-level commands with better display names
    command_map = {
        "Show Host Information": "host-info",
        "Build Dotfiles": "build",
        "Manage Symlinks": "symlinks"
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
                    # For host, we might need to prompt for value, but for simplicity, skip or use default
                    pass  # TODO: handle host input
                elif flag == "all":
                    args.extend(["-a"])
                elif flag == "dry-run":
                    args.extend(["-d"])
                elif flag == "verbose":
                    args.extend(["-v"])
                elif flag == "quiet":
                    args.extend(["-q"])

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
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
