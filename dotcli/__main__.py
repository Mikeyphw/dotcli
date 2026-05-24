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
import tempfile
from pathlib import Path
from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich.theme import Theme
from .builder import apply_main, generate_main, get_hosts
from .host_resolution import get_host, host_detection_details
from .symlinks import create_symlinks, show_symlinks_info
from .rsync import rsync_sync_main, rsync_exec_main
from .git import git_push_main, git_pull_main, git_status_main, resolve_conflicts_main
from .config_io import dump_yaml, load_yaml_with_legacy_migration
from .dotclirc_manager import (
    dotclirc_dir,
    dotclirc_fragments_exist,
    load_dotclirc,
    remove_dotclirc_host_fragment,
    save_dotclirc,
    save_dotclirc_fragment,
    split_dotclirc,
)
from .paths import DOTFILES_DIR, completions_file, config_file, legacy_config_files, hosts_file, legacy_hosts_files, tools_file
from .config_validation import format_config_error, validate_dotclirc_config, validate_hosts_config
from .bin_manager import (
    DEFAULT_COMPLETION_KINDS,
    DEFAULT_INTERPRETERS,
    add_binary,
    backup_binary,
    binary_doctor,
    binary_names,
    binary_rows,
    binary_tags,
    edit_binary_targets,
    import_binary,
    inventory_rows,
    move_binary,
    remove_binary,
    rename_binary,
    restore_binary,
    set_binary_enabled,
    show_binary,
)
from .completion_manager import (
    add_completion,
    completion_doctor as managed_completion_doctor,
    completion_inventory,
    completion_names,
    completion_rows as managed_completion_rows,
    edit_completion_targets,
    generate_completion as generate_managed_completion,
    move_completion,
    remove_completion,
    rename_completion,
    set_completion_enabled,
    show_completion,
)
from .shell_assets import (
    add_shell_asset,
    alias_doctor,
    alias_inventory,
    alias_rows,
    env_doctor,
    env_inventory,
    env_rows,
    function_doctor,
    function_inventory,
    function_rows,
    manifest_path_for_kind,
    migrate_shell_assets,
    move_shell_asset,
    remove_shell_asset,
    rename_shell_asset,
    shell_asset_editor_state,
    set_shell_asset_enabled,
    shell_asset_names,
    shell_asset_tags,
    show_shell_asset,
    update_shell_asset_content,
)
from .zsh import (
    add_group,
    add_plugin,
    add_tool,
    completion_candidates,
    completion_doctor,
    completion_install,
    completion_script,
    group_why,
    group_rows,
    hook_status,
    install_hook,
    load_zsh_plugins_manifest,
    load_tools_manifest,
    move_plugin,
    move_source,
    plugin_rows,
    remove_plugins_by_pattern,
    remove_group,
    remove_hook,
    remove_plugin,
    remove_tool,
    render_zsh,
    resolve_plugins,
    rename_group,
    set_group_enabled,
    set_group_order,
    set_mode,
    set_plugin_lazy,
    set_plugin_lucid,
    set_plugin_order,
    set_plugin_phase,
    set_plugin_enabled,
    set_plugins_enabled_by_pattern,
    set_source_order,
    set_source_phase,
    set_tool_enabled,
    startup_doctor,
    startup_plan,
    startup_trace,
    startup_why,
    source_order,
    source_rows,
    sync_tool_init,
    tool_doctor,
    tool_rows,
    tool_show,
    resolve_runtime,
    run_tool_lifecycle,
    normalize_sources,
    zsh_unused,
    zinit_blocks,
    zinit_why,
    zsh_doctor,
    zsh_files,
    zsh_missing,
    zsh_overrides,
    zsh_phases,
    zsh_why,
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
NARROW_TABLE_WIDTH = 100


def _is_narrow_terminal() -> bool:
    return console.width <= NARROW_TABLE_WIDTH


def _table_overflow(default: object, narrow: bool) -> object:
    override = os.environ.get("DOTCLI_TABLE_OVERFLOW")
    if override in {"crop", "ellipsis", "fold", "ignore"}:
        return override
    if narrow and default == "ellipsis":
        return "fold"
    return default


def _make_table(title: str, columns: list[dict[str, object]], *, narrow_headers: set[str] | None = None) -> tuple[Table, list[dict[str, object]]]:
    narrow = _is_narrow_terminal()
    active = columns
    if narrow and narrow_headers:
        active = [column for column in columns if str(column["header"]) in narrow_headers]
    table = Table(
        title=title,
        expand=False,
        pad_edge=not narrow,
        box=box.SIMPLE if narrow else box.ROUNDED,
        show_edge=not narrow,
    )
    for column in active:
        header = str(column["header"])
        kwargs = {key: value for key, value in column.items() if key not in {"header", "key", "render"}}
        kwargs["overflow"] = _table_overflow(kwargs.get("overflow", "ellipsis"), narrow)
        table.add_column(header, **kwargs)
    return table, active


def _render_table(title: str, columns: list[dict[str, object]], rows: list[object], *, narrow_headers: set[str] | None = None) -> None:
    table, active = _make_table(title, columns, narrow_headers=narrow_headers)
    for row in rows:
        rendered = []
        for column in active:
            if callable(column.get("render")):
                value = column["render"](row)
            else:
                key = str(column.get("key", ""))
                value = row.get(key, "") if isinstance(row, dict) else ""
            rendered.append(str(value))
        table.add_row(*rendered)
    console.print(table)


def _render_kv_table(title: str, items: list[tuple[str, object]]) -> None:
    table, active = _make_table(
        title,
        [
            {"header": "Field", "style": "bold", "no_wrap": True, "max_width": 18},
            {"header": "Value", "overflow": "fold"},
        ],
        narrow_headers={"Field", "Value"},
    )
    del active
    for key, value in items:
        table.add_row(str(key), str(value))
    console.print(table)


def _resolve_cli_runtime(host: str | None = None, context: str | None = None) -> dict[str, str]:
    return resolve_runtime(host, context)


class RichArgumentParser(argparse.ArgumentParser):
    def add_subparsers(self, **kwargs):
        kwargs.setdefault("parser_class", type(self))
        return super().add_subparsers(**kwargs)

    def _rich_console(self, file=None) -> Console:
        return Console(file=file or sys.stdout, theme=dracula_theme)

    def _should_use_plain_help(self, file=None) -> bool:
        stream = file or sys.stdout
        if os.environ.get("TERMUX_VERSION"):
            return True
        if not getattr(stream, "isatty", lambda: False)():
            return True
        try:
            width = shutil.get_terminal_size(fallback=(80, 24)).columns
        except OSError:
            width = 80
        return width <= 80

    def _iter_positionals(self):
        for action in self._actions:
            if isinstance(action, argparse._HelpAction):
                continue
            if isinstance(action, argparse._SubParsersAction):
                continue
            if action.option_strings:
                continue
            yield action

    def _iter_options(self):
        for action in self._actions:
            if isinstance(action, argparse._HelpAction):
                continue
            if isinstance(action, argparse._SubParsersAction):
                continue
            if not action.option_strings:
                continue
            yield action

    def _iter_subcommands(self):
        for action in self._actions:
            if isinstance(action, argparse._SubParsersAction):
                for choice_action in action._get_subactions():
                    yield choice_action.dest, choice_action.help or ""

    def print_usage(self, file=None):
        if self._should_use_plain_help(file):
            return super().print_usage(file)
        rich_console = self._rich_console(file)
        usage = self.format_usage().strip().replace("usage: ", "", 1)
        rich_console.print(Text("Usage", style="bold magenta"))
        rich_console.print(Text(usage, style="cyan"))

    def print_help(self, file=None):
        if self._should_use_plain_help(file):
            return super().print_help(file)
        rich_console = self._rich_console(file)
        usage = self.format_usage().strip().replace("usage: ", "", 1)
        rich_console.print(
            Panel(
                self.description or self.prog,
                title=f"[bold cyan]{self.prog}[/bold cyan]",
                border_style="blue",
            )
        )
        rich_console.print(Text("Usage", style="bold magenta"))
        rich_console.print(Text(usage, style="cyan"))

        positionals = list(self._iter_positionals())
        if positionals:
            table = Table(title="Arguments", header_style="bold green")
            table.add_column("Name", style="cyan")
            table.add_column("Description", style="white")
            for action in positionals:
                name = action.metavar or action.dest
                table.add_row(str(name), action.help or "")
            rich_console.print(table)

        options = list(self._iter_options())
        if options:
            table = Table(title="Options", header_style="bold yellow")
            table.add_column("Flags", style="green")
            table.add_column("Description", style="white")
            table.add_column("Default", style="magenta")
            for action in options:
                flags = ", ".join(action.option_strings)
                default = ""
                if action.default not in (None, argparse.SUPPRESS, False):
                    default = str(action.default)
                table.add_row(flags, action.help or "", default)
            rich_console.print(table)

        subcommands = list(self._iter_subcommands())
        if subcommands:
            table = Table(title="Subcommands", header_style="bold blue")
            table.add_column("Name", style="cyan")
            table.add_column("Description", style="white")
            for name, help_text in subcommands:
                table.add_row(name, help_text)
            rich_console.print(table)

    def error(self, message):
        self.print_usage(sys.stderr)
        if self._should_use_plain_help(sys.stderr):
            sys.stderr.write(f"{self.prog}: error: {message}\n")
        else:
            self._rich_console(sys.stderr).print(f"[bold red]error:[/bold red] {message}")
        self.exit(2)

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
    data = load_dotclirc(path, legacy_config_files())
    validate_dotclirc_config(data, dotclirc_dir(path))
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


def _edit_text_buffer(initial: str, *, suffix: str = ".txt") -> str:
    with tempfile.NamedTemporaryFile("w+", encoding="utf-8", suffix=suffix, delete=False) as handle:
        handle.write(initial)
        handle.flush()
        temp_path = Path(handle.name)
    try:
        _open_in_editor(temp_path)
        return temp_path.read_text(encoding="utf-8")
    finally:
        temp_path.unlink(missing_ok=True)


def _edit_shell_asset_entry(kind: str, key_or_name: str) -> dict[str, str]:
    state = shell_asset_editor_state(kind, key_or_name)
    updated = _edit_text_buffer(str(state["content"]), suffix=str(state["suffix"]))
    result = update_shell_asset_content(kind, key_or_name, updated.rstrip("\n"))
    return {"name": result["name"], "key": result["key"]}


def _friendly_error(exc: Exception) -> None:
    message = str(exc).strip() or exc.__class__.__name__
    console.print(f"[red]{message}[/red]")
    raise SystemExit(1)


def _guarded(callable_obj, *args, **kwargs):
    try:
        return callable_obj(*args, **kwargs)
    except SystemExit:
        raise
    except (ValueError, RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        _friendly_error(exc)


def _pick_or_prompt_name(
    value: str | None,
    *,
    prompt_label: str,
    options: list[str] | None = None,
    input_prompt: str | None = None,
) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    selected = None
    if options:
        selected = run_fzf(options, f"Select {prompt_label}: ")
        if selected:
            return selected
    if input_prompt:
        try:
            entered = input(input_prompt).strip()
        except OSError:
            return None
        if entered:
            return entered
    return None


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
        return ["--all-hosts"]
    if selected:
        return ["--for-host", selected]
    return []


def _prompt_context_selection() -> list[str]:
    contexts = completion_candidates("runtime_contexts")
    if not contexts:
        return []
    options = ["Default Context"] + contexts
    selected = run_fzf(options, "Select shell context: ")
    if not selected or selected == "Default Context":
        return []
    return ["-C", selected]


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


def _checklist_options(rows, key):
    options = []
    mapping = {}
    for row in rows:
        name = str(row.get(key, ""))
        state = "on" if row.get("enabled", True) else "off"
        active = "active" if row.get("active_for_host", False) else "inactive"
        label = f"[{state}] {name} ({active})"
        options.append(label)
        mapping[label] = name
    return options, mapping



def interactive_menu():
    """Interactive menu using fzf for command selection."""
    command_map = {
        "Show Host Information": "host-info",
        "Manage Hosts": "host",
        "Generate Local State": "generate",
        "Apply Local State": "apply",
        "Manage Symlinks": "symlinks",
        "Rsync Operations": "rsync",
        "Git Operations": "git",
        "Prune Backup Files": "prune",
        "Zsh / Zinit": "zsh",
        "Manage Tools": "tool",
        "Manage Binaries": "bin",
        "Manage Completions": "completion",
        "Manage Aliases": "alias",
        "Manage Environment Variables": "env",
        "Manage Functions": "function",
    }
    selected_display = run_fzf(list(command_map.keys()), "Select a command: ")
    if not selected_display:
        return ["--help"]

    selected_command = command_map[selected_display]
    args = [selected_command]

    if selected_command in {"generate", "apply"}:
        if selected_command == "generate":
            args.extend(_prompt_host_selection(include_all=True))
            flag_map = {
                "Verbose Output": "-v",
                "Quiet Mode": "-q",
                "Dry Run (no changes)": "--dry-run",
                "Force Refresh": "--refresh",
                "Regenerate compatibility files for all hosts": "--all-hosts",
                "Delete Existing Generated Shell Files": "--delete-generated",
            }
        else:
            args.extend(_prompt_host_selection(include_all=False))
            flag_map = {
                "Verbose Output": "-v",
                "Quiet Mode": "-q",
                "Dry Run (no changes)": "--dry-run",
                "Force Refresh": "--refresh",
                "Force Replace Unmanaged Targets": "-f",
            }
        for display_flag in run_fzf_multi(list(flag_map.keys()), f"Toggle {selected_command} options (TAB to select): "):
            value = flag_map[display_flag]
            if value == "--all-hosts" and "--for-host" in args:
                continue
            args.append(value)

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
            flag_map = {"Dry Run (no changes)": "-d", "Verbose Output": "-v", "Auto-add files": "--auto-add", "Pull on all hosts after push": "--all-hosts"}
        elif selected_sub == "pull":
            flag_map = {"Dry Run (no changes)": "-d", "Verbose Output": "-v", "Pull from all hosts": "--all-hosts"}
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
            "Show Files": ["files"],
            "Show Missing": ["missing"],
            "Show Unused": ["unused"],
            "Show Overrides": ["overrides"],
            "Show Phases": ["phases"],
            "Show Trace": ["trace"],
            "List Sources": ["sources", "list"],
            "Why Source Is Loaded": ["sources", "why"],
            "Normalize Sources": ["sources", "normalize"],
            "Why Is This Loaded": ["why"],
            "Hook Status": ["hook", "status"],
            "Install Hook": ["hook", "install"],
            "Remove Hook": ["hook", "remove"],
            "Completion Script": ["completion", "script"],
            "Install Completion": ["completion", "install"],
            "Completion Doctor": ["completion", "doctor"],
            "Zinit Doctor": ["zinit", "doctor"],
            "Zinit Order": ["zinit", "order"],
            "Zinit Blocks": ["zinit", "blocks"],
            "Zinit Completions": ["zinit", "completions"],
            "Zinit Why": ["zinit", "why"],
            "List Plugins": ["plugins", "list"],
            "Toggle Plugin": ["plugins", "toggle"],
            "Enable Plugin": ["plugins", "enable"],
            "Disable Plugin": ["plugins", "disable"],
            "Add Plugin": ["plugins", "add"],
            "Add Plugin (Interactive)": ["plugins", "add", "--interactive"],
            "Remove Plugin": ["plugins", "remove"],
            "Move Plugin": ["plugins", "move"],
            "Checklist Toggle Plugins": ["plugins", "checklist"],
            "List Groups": ["groups", "list"],
            "Toggle Group": ["groups", "toggle"],
            "Enable Group": ["groups", "enable"],
            "Disable Group": ["groups", "disable"],
            "Add Group": ["groups", "add"],
            "Add Group (Interactive)": ["groups", "add", "--interactive"],
            "Remove Group": ["groups", "remove"],
            "Rename Group": ["groups", "rename"],
            "Checklist Toggle Groups": ["groups", "checklist"],
        }
        selected_display_sub = run_fzf(list(zsh_sub_map.keys()), "Select zsh action: ")
        if not selected_display_sub:
            return ["--help"]
        args.extend(zsh_sub_map[selected_display_sub])

        if args[1] in {"render", "doctor", "source-order", "files", "missing", "unused", "overrides", "phases", "trace"} or (args[1] == "completion" and args[2] == "doctor") or (args[1] == "zinit" and args[2] in {"doctor", "order", "blocks", "completions"}):
            args.extend(_prompt_host_selection(include_all=False))
            args.extend(_prompt_context_selection())

        if args[1] == "why":
            target = input("Enter file, target, or plugin name: ").strip()
            if target:
                args.append(target)
                args.extend(_prompt_host_selection(include_all=False))
                args.extend(_prompt_context_selection())

        if args[1] == "zinit" and args[2] == "why":
            target = input("Enter plugin name: ").strip()
            if target:
                args.append(target)
                args.extend(_prompt_host_selection(include_all=False))
                args.extend(_prompt_context_selection())

        if args[1] == "plugins":
            if args[2] in {"list"}:
                args.extend(_prompt_host_selection(include_all=False))
                args.extend(_prompt_context_selection())
            elif args[2] in {"toggle", "enable", "disable", "remove"}:
                rows = plugin_rows()
                options = [row["plugin"] for row in rows if row.get("plugin")]
                selected_plugin = run_fzf(options, "Select plugin: ")
                if selected_plugin:
                    args.append(selected_plugin)
                    if args[2] in {"toggle", "enable", "disable"}:
                        args.extend(_prompt_host_selection(include_all=False))
            elif args[2] == "add":
                if "--interactive" in args:
                    selected_group = run_fzf([row["group"] for row in group_rows()], "Select target group: ")
                    selected_plugin = input("Enter plugin name: ").strip()
                    if selected_group and selected_plugin:
                        args.extend([selected_plugin, "-g", selected_group])
                else:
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
            elif args[2] == "checklist":
                host_args = _prompt_host_selection(include_all=False)
                context_args = _prompt_context_selection()
                host_value = host_args[1] if host_args else None
                context_value = context_args[1] if context_args else "user"
                rows = plugin_rows(host_value, context_value)
                options, mapping = _checklist_options(rows, "plugin")
                for selected in run_fzf_multi(options, "Toggle plugins (TAB to select): "):
                    plugin_name = mapping.get(selected)
                    if plugin_name:
                        args.extend([plugin_name])
                args.extend(host_args)
                args.extend(context_args)

        if args[1] == "groups":
            if args[2] == "list":
                args.extend(_prompt_host_selection(include_all=False))
                args.extend(_prompt_context_selection())
            elif args[2] in {"toggle", "enable", "disable", "remove"}:
                rows = group_rows()
                selected_group = run_fzf([row["group"] for row in rows if row.get("group")], "Select group: ")
                if selected_group:
                    args.append(selected_group)
                    if args[2] in {"toggle", "enable", "disable"}:
                        args.extend(_prompt_host_selection(include_all=False))
            elif args[2] == "add":
                if "--interactive" not in args:
                    new_group = input("Enter new group name: ").strip()
                    if new_group:
                        args.append(new_group)
            elif args[2] == "rename":
                rows = group_rows()
                selected_group = run_fzf([row["group"] for row in rows if row.get("group")], "Select group to rename: ")
                new_group = input("Enter new group name: ").strip()
                if selected_group and new_group:
                    args.extend([selected_group, new_group])
            elif args[2] == "checklist":
                host_args = _prompt_host_selection(include_all=False)
                context_args = _prompt_context_selection()
                host_value = host_args[1] if host_args else None
                context_value = context_args[1] if context_args else "user"
                rows = group_rows(host_value, context_value)
                options, mapping = _checklist_options(rows, "group")
                for selected in run_fzf_multi(options, "Toggle groups (TAB to select): "):
                    group_name = mapping.get(selected)
                    if group_name:
                        args.extend([group_name])
                args.extend(host_args)
                args.extend(context_args)

        if args[1] == "sources":
            if args[2] in {"list"}:
                args.extend(_prompt_host_selection(include_all=False))
                args.extend(_prompt_context_selection())
            elif args[2] == "why":
                target = input("Enter logical source name: ").strip()
                if target:
                    args.append(target)
                    args.extend(_prompt_host_selection(include_all=False))
                    args.extend(_prompt_context_selection())
            elif args[2] == "normalize":
                pass

    elif selected_command == "tool":
        tool_sub_map = {
            "List Tools": ["list"],
            "Show Tool": ["show"],
            "Add Tool": ["add"],
            "Add Tool (Interactive)": ["add", "--interactive"],
            "Edit Tools File": ["edit"],
            "Remove Tool": ["remove"],
            "Toggle Tool": ["toggle"],
            "Enable Tool": ["enable"],
            "Disable Tool": ["disable"],
            "Install Tool": ["install"],
            "Uninstall Tool": ["uninstall"],
            "Update Tool": ["update"],
            "Tool Doctor": ["doctor"],
            "Checklist Toggle Tools": ["checklist"],
            "Sync Tool Init": ["sync-init"],
        }
        selected_display_sub = run_fzf(list(tool_sub_map.keys()), "Select tool action: ")
        if not selected_display_sub:
            return ["--help"]
        args.extend(tool_sub_map[selected_display_sub])
        if args[1] in {"list", "doctor", "checklist"}:
            args.extend(_prompt_host_selection(include_all=False))
            args.extend(_prompt_context_selection())
        if args[1] in {"show", "remove", "toggle", "enable", "disable", "install", "uninstall", "update"}:
            selected_tool = run_fzf([row["name"] for row in tool_rows()], "Select tool: ")
            if selected_tool:
                args.append(selected_tool)
                if args[1] in {"toggle", "enable", "disable", "install", "uninstall", "update", "doctor"}:
                    args.extend(_prompt_host_selection(include_all=False))
                    args.extend(_prompt_context_selection())
        elif args[1] == "edit":
            pass
        elif args[1] == "add":
            tool_name = input("Enter tool name: ").strip()
            if tool_name:
                args.append(tool_name)
        elif args[1] == "checklist":
            rows = tool_rows()
            options, mapping = _checklist_options(rows, "name")
            for selected in run_fzf_multi(options, "Toggle tools (TAB to select): "):
                tool_name = mapping.get(selected)
                if tool_name:
                    args.extend([tool_name])

    elif selected_command == "bin":
        bin_sub_map = {
            "List Binaries": ["list"],
            "Detailed List": ["list", "--detailed"],
            "Show Binary": ["show"],
            "Add Binary": ["add"],
            "Add Binary (Interactive)": ["add", "--interactive"],
            "Import Existing Binary": ["import"],
            "Edit Binary": ["edit"],
            "Rename Binary": ["rename"],
            "Move Binary": ["move"],
            "Remove Binary": ["remove"],
            "Enable Binary": ["enable"],
            "Disable Binary": ["disable"],
            "Toggle Binary": ["toggle"],
            "Backup Binary": ["backup"],
            "Restore Binary": ["restore"],
            "Binary Doctor": ["doctor"],
            "Inventory": ["inventory"],
            "Orphaned Completions": ["orphaned"],
            "Checklist Toggle Binaries": ["checklist"],
            "Shadow Map": ["shadow-map"],
        }
        selected_display_sub = run_fzf(list(bin_sub_map.keys()), "Select binary action: ")
        if not selected_display_sub:
            return ["--help"]
        args.extend(bin_sub_map[selected_display_sub])
        if args[1] in {"list", "inventory", "orphaned", "shadow-map", "doctor", "checklist"}:
            scope = run_fzf(["Any Scope", "common", "host"], "Select binary scope: ")
            if scope == "common":
                args.extend(["--scope", "common"])
            elif scope == "host":
                args.extend(["--scope", "host"])
                host_args = _prompt_host_selection(include_all=False)
                if host_args:
                    args.extend(host_args)
            elif args[1] == "list" and "--detailed" not in args:
                pass
        if args[1] in {"show", "edit", "rename", "move", "remove", "enable", "disable", "toggle", "backup", "restore"}:
            selected_binary = run_fzf(binary_names(), "Select binary: ")
            if selected_binary:
                args.append(selected_binary)
            if args[1] == "rename" and selected_binary:
                new_name = input("Enter new binary name: ").strip()
                if new_name:
                    args.append(new_name)
            elif args[1] == "move" and selected_binary:
                target_scope = run_fzf(["common", "host"], "Move to scope: ")
                if target_scope:
                    args.extend(["--to", target_scope])
                    if target_scope == "host":
                        args.extend(_prompt_host_selection(include_all=False))
            elif args[1] == "edit":
                if run_fzf(["Binary Only", "Binary + Completion"], "Edit what: ") == "Binary + Completion":
                    args.append("--completion")
        elif args[1] == "add":
            if "--interactive" not in args:
                name = input("Enter binary name: ").strip()
                if name:
                    args.append(name)
                scope = run_fzf(["common", "host"], "Select binary scope: ")
                if scope:
                    args.extend(["--scope", scope])
                    if scope == "host":
                        args.extend(_prompt_host_selection(include_all=False))
                if run_fzf(["No Completion", "Create Completion Stub"], "Completion setup: ") == "Create Completion Stub":
                    args.append("--with-completion")
        elif args[1] == "import":
            import_path = input("Enter path to adopt: ").strip()
            if import_path:
                args.append(import_path)
        elif args[1] == "checklist":
            rows = binary_rows(host=get_host(), include_completion_assets=False)
            options, mapping = _checklist_options(
                [
                    {
                        "name": row["name"],
                        "enabled": row["enabled"],
                        "active_for_host": row["completion_status"] in {"matched", "generated"},
                    }
                    for row in rows
                ],
                "name",
            )
            for selected in run_fzf_multi(options, "Toggle binaries (TAB to select): "):
                binary_name = mapping.get(selected)
                if binary_name:
                    args.extend([binary_name])

    elif selected_command == "completion":
        completion_sub_map = {
            "List Completions": ["list"],
            "Show Completion": ["show"],
            "Add Completion": ["add"],
            "Add Completion (Interactive)": ["add", "--interactive"],
            "Edit Completion": ["edit"],
            "Rename Completion": ["rename"],
            "Move Completion": ["move"],
            "Remove Completion": ["remove"],
            "Enable Completion": ["enable"],
            "Disable Completion": ["disable"],
            "Toggle Completion": ["toggle"],
            "Generate Completion": ["generate"],
            "Completion Doctor": ["doctor"],
            "Completion Inventory": ["inventory"],
            "Checklist Toggle Completions": ["checklist"],
        }
        selected_display_sub = run_fzf(list(completion_sub_map.keys()), "Select completion action: ")
        if not selected_display_sub:
            return ["--help"]
        args.extend(completion_sub_map[selected_display_sub])
        if args[1] in {"list", "doctor", "inventory", "checklist"}:
            scope = run_fzf(["Any Scope", "common", "host"], "Select completion scope: ")
            if scope == "common":
                args.extend(["--scope", "common"])
            elif scope == "host":
                args.extend(["--scope", "host"])
                host_args = _prompt_host_selection(include_all=False)
                if host_args:
                    args.extend(host_args)
            args.extend(_prompt_context_selection() if args[1] in {"list", "doctor", "checklist"} else [])
        if args[1] in {"show", "edit", "rename", "move", "remove", "enable", "disable", "toggle", "generate"}:
            selected_completion = run_fzf(completion_names(), "Select completion: ")
            if selected_completion:
                args.append(selected_completion)
            if args[1] == "rename" and selected_completion:
                new_name = input("Enter new completion name: ").strip()
                if new_name:
                    args.append(new_name)
            elif args[1] == "move" and selected_completion:
                target_scope = run_fzf(["common", "host"], "Move to scope: ")
                if target_scope:
                    args.extend(["--to", target_scope])
                    if target_scope == "host":
                        args.extend(_prompt_host_selection(include_all=False))
        elif args[1] == "add":
            if "--interactive" not in args:
                name = input("Enter completion name: ").strip()
                if name:
                    args.append(name)
                target_name = input("Enter command target name: ").strip()
                if target_name:
                    args.extend(["--target-name", target_name])
                scope = run_fzf(["common", "host"], "Select completion scope: ")
                if scope:
                    args.extend(["--scope", scope])
                    if scope == "host":
                        args.extend(_prompt_host_selection(include_all=False))
        elif args[1] == "checklist":
            rows = managed_completion_rows(host=get_host(), context="user")
            options, mapping = _checklist_options(rows, "name")
            for selected in run_fzf_multi(options, "Toggle completions (TAB to select): "):
                completion_name = mapping.get(selected)
                if completion_name:
                    args.extend([completion_name])

    elif selected_command in {"alias", "env", "function"}:
        display_label = {"alias": "Alias", "env": "Environment Variable", "function": "Function"}[selected_command]
        sub_map = {
            f"List {display_label}s": ["list"],
            f"Show {display_label}": ["show"],
            f"Add {display_label}": ["add"],
            f"Edit {display_label}s File": ["edit"],
            f"Remove {display_label}": ["remove"],
            f"Move {display_label}": ["move"],
            f"Rename {display_label}": ["rename"],
            f"Toggle {display_label}": ["toggle"],
            f"Enable {display_label}": ["enable"],
            f"Disable {display_label}": ["disable"],
            f"{display_label} Doctor": ["doctor"],
            f"{display_label} Inventory": ["inventory"],
            f"Checklist Toggle {display_label}s": ["checklist"],
        }
        selected_display_sub = run_fzf(list(sub_map.keys()), f"Select {selected_command} action: ")
        if not selected_display_sub:
            return ["--help"]
        args.extend(sub_map[selected_display_sub])
        row_map = {"alias": alias_rows, "env": env_rows, "function": function_rows}
        if args[1] in {"list", "doctor", "checklist"}:
            args.extend(_prompt_host_selection(include_all=False))
            args.extend(_prompt_context_selection())
        if args[1] in {"show", "remove", "rename", "move", "toggle", "enable", "disable"}:
            rows = row_map[selected_command]()
            selected_name = run_fzf([row["name"] for row in rows if row.get("name")], f"Select {selected_command}: ")
            if selected_name:
                args.append(selected_name)
            if args[1] == "rename" and selected_name:
                new_name = input(f"Enter new {selected_command} name: ").strip()
                if new_name:
                    args.append(new_name)
            elif args[1] == "move" and selected_name:
                target_scope = run_fzf(["common", "host"], "Move to scope: ")
                if target_scope:
                    args.extend(["--to", target_scope])
                    if target_scope == "host":
                        args.extend(_prompt_host_selection(include_all=False))
        elif args[1] == "add":
            entry_name = input(f"Enter {selected_command} name: ").strip()
            if entry_name:
                args.append(entry_name)
            scope = run_fzf(["common", "host"], "Select scope: ")
            if scope:
                args.extend(["--scope", scope])
                if scope == "host":
                    args.extend(_prompt_host_selection(include_all=False))
            if selected_command == "function":
                body = input("Enter function body: ").strip()
                if body:
                    args.extend(["--body", body])
            else:
                value = input("Enter value: ").strip()
                if value:
                    args.extend(["--value", value])
                if selected_command == "env" and run_fzf(["No", "Yes"], "Store as encrypted secret? ") == "Yes":
                    args.append("--secret")
        elif args[1] == "checklist":
            rows = row_map[selected_command](get_host(), "user")
            options, mapping = _checklist_options(rows, "name")
            for selected in run_fzf_multi(options, f"Toggle {selected_command}s (TAB to select): "):
                name = mapping.get(selected)
                if name:
                    args.extend([name])

    return args


def _main_impl():
    # If no arguments provided, use interactive menu
    if len(sys.argv) == 1:
        interactive_args = interactive_menu()
        if interactive_args == ["--help"]:
            parser = RichArgumentParser(description="Dotfile Build System CLI")
            parser.print_help()
            return
        sys.argv.extend(interactive_args)

    parser = RichArgumentParser(description="Dotfile Build System CLI")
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

    config_parser = subparsers.add_parser("config", help="Manage dotcli configuration files")
    config_subparsers = config_parser.add_subparsers(dest="config_command", help="Config commands")
    split_parser = config_subparsers.add_parser("split-dotclirc", help="Split dotclirc.yaml into canonical fragments")
    split_parser.add_argument("--force", action="store_true", help="Overwrite existing fragments")

    bin_parser = subparsers.add_parser("bin", help="Manage repo-tracked binaries and scripts")
    bin_subparsers = bin_parser.add_subparsers(dest="bin_command", help="Binary commands")

    bin_list_parser = bin_subparsers.add_parser("list", help="List managed binaries")
    bin_list_parser.add_argument("--detailed", action="store_true", help="Show detailed binary metadata")
    bin_list_parser.add_argument("--scope", choices=("common", "host"), help="Filter by scope")
    bin_list_parser.add_argument("-H", "--for-host", dest="host", help="Filter host-scoped entries by host (default: current host)")
    bin_list_parser.add_argument("--unmanaged", action="store_true", help="Include unmanaged bin assets in the output")
    bin_list_parser.add_argument("--include-completion-assets", action="store_true", help="Include completion-only managed assets")

    bin_show_parser = bin_subparsers.add_parser("show", help="Show a managed binary entry")
    bin_show_parser.add_argument("name", nargs="?", help="Binary name")

    bin_add_parser = bin_subparsers.add_parser("add", help="Add a managed binary entry")
    bin_add_parser.add_argument("name", nargs="?", help="Binary name")
    bin_add_parser.add_argument("--scope", choices=("common", "host"), default="common", help="Binary scope")
    bin_add_parser.add_argument("-H", "--for-host", dest="host", help="Host when using host scope (default: current host)")
    bin_add_parser.add_argument("--description", default="", help="Optional description")
    bin_add_parser.add_argument("--kind", choices=("script", "binary", "wrapper", "symlink"), default="script", help="Binary kind")
    bin_add_parser.add_argument("--interpreter", help="Interpreter hint")
    bin_add_parser.add_argument("--with-completion", action="store_true", dest="with_completion", help="Create a paired completion asset and open it after the binary")
    bin_add_parser.add_argument("--completion-kind", choices=tuple(DEFAULT_COMPLETION_KINDS), default="zsh", help="Completion script kind")
    bin_add_parser.add_argument("--generated-by", help="Shell command that emits the completion script")
    bin_add_parser.add_argument("--tags", nargs="*", default=[], help="Optional tags")
    bin_add_parser.add_argument("--interactive", action="store_true", help="Prompt for binary details interactively; required when omitting name")

    bin_import_parser = bin_subparsers.add_parser("import", help="Adopt an existing bin file into the manifest")
    bin_import_parser.add_argument("path", help="Path to a file under dotfiles/*/bin")
    bin_import_parser.add_argument("--name", help="Optional manifest name override")
    bin_import_parser.add_argument("--description", default="", help="Optional description")
    bin_import_parser.add_argument("--tags", nargs="*", default=[], help="Optional tags")

    bin_edit_parser = bin_subparsers.add_parser("edit", help="Open the managed binary in $EDITOR")
    bin_edit_parser.add_argument("name", help="Binary name")
    bin_edit_parser.add_argument("--completion", action="store_true", help="Also open the paired completion file")

    bin_remove_parser = bin_subparsers.add_parser("remove", help="Remove a managed binary")
    bin_remove_parser.add_argument("name", nargs="?", help="Binary name")

    bin_move_parser = bin_subparsers.add_parser("move", help="Move a binary between common and host scope")
    bin_move_parser.add_argument("name", nargs="?", help="Binary name")
    bin_move_parser.add_argument("--to", choices=("common", "host"), help="Destination scope")
    bin_move_parser.add_argument("-H", "--for-host", dest="host", help="Destination host when moving to host scope (default: current host)")

    bin_rename_parser = bin_subparsers.add_parser("rename", help="Rename a managed binary")
    bin_rename_parser.add_argument("name", nargs="?", help="Current binary name")
    bin_rename_parser.add_argument("new_name", nargs="?", help="New binary name")

    for command_name in ("enable", "disable", "toggle", "backup", "restore"):
        parser_item = bin_subparsers.add_parser(command_name, help=f"{command_name.replace('-', ' ').title()} a binary")
        parser_item.add_argument("name", nargs="?", help="Binary name")

    bin_doctor_parser = bin_subparsers.add_parser("doctor", help="Diagnose managed binaries")
    bin_doctor_parser.add_argument("name", nargs="?", help="Optional binary name")

    bin_inventory_parser = bin_subparsers.add_parser("inventory", help="Scan managed and unmanaged bin assets")
    bin_inventory_parser.add_argument("--scope", choices=("common", "host"), help="Filter by scope")
    bin_inventory_parser.add_argument("-H", "--for-host", dest="host", help="Filter host-scoped entries by host (default: current host)")

    bin_orphaned_parser = bin_subparsers.add_parser("orphaned", help="Show orphaned completion files")
    bin_orphaned_parser.add_argument("--scope", choices=("common", "host"), help="Filter by scope")
    bin_orphaned_parser.add_argument("-H", "--for-host", dest="host", help="Filter host-scoped entries by host (default: current host)")

    bin_subparsers.add_parser("shadow-map", help="Show common-vs-host command shadowing")

    bin_checklist_parser = bin_subparsers.add_parser("checklist", help="Toggle multiple binaries from an fzf checklist")
    bin_checklist_parser.add_argument("names", nargs="*", help="Optional binary names to toggle directly")
    bin_checklist_parser.add_argument("--include-completion-assets", action="store_true", help="Include completion-only managed assets")

    def _add_shell_asset_parsers(command_name: str, help_text: str):
        parser = subparsers.add_parser(command_name, help=help_text)
        sub = parser.add_subparsers(dest=f"{command_name}_command", help=f"{command_name.title()} commands")
        list_parser = sub.add_parser("list", help=f"List managed {command_name} entries")
        list_parser.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect (default: current host)")
        list_parser.add_argument("-C", "--context", help="Specific shell context to inspect (default: current context)")
        show_parser = sub.add_parser("show", help=f"Show a managed {command_name} entry")
        show_parser.add_argument("name", nargs="?", help=f"{command_name.title()} name")
        add_parser = sub.add_parser("add", help=f"Add a managed {command_name} entry")
        add_parser.add_argument("name", nargs="?", help=f"{command_name.title()} name")
        add_parser.add_argument("--value", default="", help="Value for alias/env entries")
        add_parser.add_argument("--body", default="", help="Body for function entries")
        add_parser.add_argument("--scope", choices=("common", "host"), default="common", help="Entry scope")
        add_parser.add_argument("-H", "--for-host", dest="host", help="Host when using host scope (default: current host)")
        add_parser.add_argument("-C", "--context", dest="contexts", action="append", help="Restrict entry to one or more shell contexts")
        add_parser.add_argument("--description", default="", help="Optional description")
        add_parser.add_argument("--tags", nargs="*", default=[], help="Optional tags")
        if command_name == "env":
            add_parser.add_argument("--secret", action="store_true", help="Store the value in the encrypted secret registry")
            add_parser.add_argument("--secret-ref", help="Explicit secret reference key")
        edit_parser = sub.add_parser("edit", help=f"Edit a managed {command_name} entry or open the manifest")
        edit_parser.add_argument("name", nargs="?", help=f"Optional {command_name.title()} name")
        remove_parser = sub.add_parser("remove", help=f"Remove a managed {command_name} entry")
        remove_parser.add_argument("name", nargs="?", help=f"{command_name.title()} name")
        move_parser = sub.add_parser("move", help=f"Move a managed {command_name} entry between scopes")
        move_parser.add_argument("name", nargs="?", help=f"{command_name.title()} name")
        move_parser.add_argument("--to", choices=("common", "host"), help="Destination scope")
        move_parser.add_argument("-H", "--for-host", dest="host", help="Destination host when moving to host scope (default: current host)")
        rename_parser = sub.add_parser("rename", help=f"Rename a managed {command_name} entry")
        rename_parser.add_argument("name", nargs="?", help=f"Current {command_name} name")
        rename_parser.add_argument("new_name", nargs="?", help="New name")
        for action_name in ("enable", "disable", "toggle"):
            action_parser = sub.add_parser(action_name, help=f"{action_name.title()} a managed {command_name} entry")
            action_parser.add_argument("name", nargs="?", help=f"{command_name.title()} name")
        doctor_parser = sub.add_parser("doctor", help=f"Diagnose managed {command_name} entries")
        doctor_parser.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect (default: current host)")
        doctor_parser.add_argument("-C", "--context", help="Specific shell context to inspect (default: current context)")
        sub.add_parser("inventory", help=f"Show unmanaged leftover {command_name} blocks")
        checklist_parser = sub.add_parser("checklist", help=f"Toggle multiple {command_name} entries from an fzf checklist")
        checklist_parser.add_argument("names", nargs="*", help=f"Optional {command_name} names to toggle directly")
        checklist_parser.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect (default: current host)")
        checklist_parser.add_argument("-C", "--context", help="Specific shell context to inspect (default: current context)")
        return parser

    alias_parser = _add_shell_asset_parsers("alias", "Manage shell aliases")
    env_parser = _add_shell_asset_parsers("env", "Manage shell environment variables")
    function_parser = _add_shell_asset_parsers("function", "Manage shell functions")

    completion_parser = subparsers.add_parser("completion", help="Manage repo-tracked shell completion assets")
    completion_subparsers = completion_parser.add_subparsers(dest="completion_command", help="Completion commands")
    completion_list_parser = completion_subparsers.add_parser("list", help="List managed completions")
    completion_list_parser.add_argument("--scope", choices=("common", "host"), help="Filter by scope")
    completion_list_parser.add_argument("-H", "--for-host", dest="host", help="Filter host-scoped entries by host (default: current host)")
    completion_list_parser.add_argument("-C", "--context", help="Specific shell context to inspect (default: current context)")
    completion_show_parser = completion_subparsers.add_parser("show", help="Show a managed completion entry")
    completion_show_parser.add_argument("name", nargs="?", help="Completion name")
    completion_add_parser = completion_subparsers.add_parser("add", help="Add a managed completion entry")
    completion_add_parser.add_argument("name", nargs="?", help="Completion name")
    completion_add_parser.add_argument("--target-name", help="Command name completed by this file")
    completion_add_parser.add_argument("--scope", choices=("common", "host"), default="common", help="Completion scope")
    completion_add_parser.add_argument("-H", "--for-host", dest="host", help="Host when using host scope (default: current host)")
    completion_add_parser.add_argument("-C", "--context", dest="contexts", action="append", help="Restrict entry to one or more shell contexts")
    completion_add_parser.add_argument("--description", default="", help="Optional description")
    completion_add_parser.add_argument("--kind", choices=tuple(DEFAULT_COMPLETION_KINDS), default="zsh", help="Completion script kind")
    completion_add_parser.add_argument("--generated-by", help="Shell command that emits the completion script")
    completion_add_parser.add_argument("--binary", help="Optional managed binary name this completion belongs to")
    completion_add_parser.add_argument("--aliases", nargs="*", default=[], help="Optional extra #compdef targets")
    completion_add_parser.add_argument("--tags", nargs="*", default=[], help="Optional tags")
    completion_add_parser.add_argument("--interactive", action="store_true", help="Prompt for completion details interactively; required when omitting name")
    completion_edit_parser = completion_subparsers.add_parser("edit", help="Open the managed completion in $EDITOR")
    completion_edit_parser.add_argument("name", nargs="?", help="Completion name")
    completion_remove_parser = completion_subparsers.add_parser("remove", help="Remove a managed completion")
    completion_remove_parser.add_argument("name", nargs="?", help="Completion name")
    completion_move_parser = completion_subparsers.add_parser("move", help="Move a completion between common and host scope")
    completion_move_parser.add_argument("name", nargs="?", help="Completion name")
    completion_move_parser.add_argument("--to", choices=("common", "host"), help="Destination scope")
    completion_move_parser.add_argument("-H", "--for-host", dest="host", help="Destination host when moving to host scope (default: current host)")
    completion_rename_parser = completion_subparsers.add_parser("rename", help="Rename a managed completion")
    completion_rename_parser.add_argument("name", nargs="?", help="Current completion name")
    completion_rename_parser.add_argument("new_name", nargs="?", help="New completion name")
    for command_name in ("enable", "disable", "toggle", "generate"):
        parser_item = completion_subparsers.add_parser(command_name, help=f"{command_name.title()} a managed completion")
        parser_item.add_argument("name", nargs="?", help="Completion name")
    completion_doctor_parser = completion_subparsers.add_parser("doctor", help="Diagnose managed completions")
    completion_doctor_parser.add_argument("name", nargs="?", help="Optional completion name")
    completion_doctor_parser.add_argument("--scope", choices=("common", "host"), help="Filter by scope")
    completion_doctor_parser.add_argument("-H", "--for-host", dest="host", help="Filter host-scoped entries by host (default: current host)")
    completion_doctor_parser.add_argument("-C", "--context", help="Specific shell context to inspect (default: current context)")
    completion_inventory_parser = completion_subparsers.add_parser("inventory", help="Show orphaned completion files")
    completion_inventory_parser.add_argument("--scope", choices=("common", "host"), help="Filter by scope")
    completion_inventory_parser.add_argument("-H", "--for-host", dest="host", help="Filter host-scoped entries by host (default: current host)")
    completion_checklist_parser = completion_subparsers.add_parser("checklist", help="Toggle multiple completions from an fzf checklist")
    completion_checklist_parser.add_argument("names", nargs="*", help="Optional completion names to toggle directly")
    completion_checklist_parser.add_argument("--scope", choices=("common", "host"), help="Filter by scope")
    completion_checklist_parser.add_argument("-H", "--for-host", dest="host", help="Filter host-scoped entries by host (default: current host)")
    completion_checklist_parser.add_argument("-C", "--context", help="Specific shell context to inspect (default: current context)")

    tool_parser = subparsers.add_parser("tool", help="Manage shell tool integrations")
    tool_subparsers = tool_parser.add_subparsers(dest="tool_command", help="Tool commands")
    tool_list_parser = tool_subparsers.add_parser("list", help="List tools")
    tool_list_parser.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect")
    tool_list_parser.add_argument("-C", "--context", help="Specific shell context to inspect")
    tool_show_parser = tool_subparsers.add_parser("show", help="Show tool metadata")
    tool_show_parser.add_argument("name", nargs="?", help="Tool name")
    tool_show_parser.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect")
    tool_show_parser.add_argument("-C", "--context", help="Specific shell context to inspect")
    tool_add_parser = tool_subparsers.add_parser("add", help="Add a tool")
    tool_add_parser.add_argument("name", nargs="?", help="Tool name")
    tool_add_parser.add_argument("--interactive", action="store_true", help="Prompt for tool details interactively")
    tool_subparsers.add_parser("edit", help="Open tools.yaml in $EDITOR")
    tool_remove_parser = tool_subparsers.add_parser("remove", help="Remove a tool")
    tool_remove_parser.add_argument("name", nargs="?", help="Tool name")
    for command_name in ("enable", "disable", "toggle", "install", "uninstall", "update"):
        parser_item = tool_subparsers.add_parser(command_name, help=f"{command_name.title()} a tool")
        parser_item.add_argument("name", nargs="?", help="Tool name")
        parser_item.add_argument("-H", "--for-host", dest="host", help="Specific host scope")
        parser_item.add_argument("-C", "--context", help="Specific shell context scope")
    tool_doctor_parser = tool_subparsers.add_parser("doctor", help="Diagnose tool state")
    tool_doctor_parser.add_argument("name", nargs="?", help="Optional tool name")
    tool_doctor_parser.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect")
    tool_doctor_parser.add_argument("-C", "--context", help="Specific shell context to inspect")
    tool_subparsers.add_parser("check", help="List current tool availability")
    tool_subparsers.add_parser("sync-init", help="Regenerate the managed tool init sourcing file")
    tool_checklist_parser = tool_subparsers.add_parser("checklist", help="Toggle multiple tools from an fzf checklist")
    tool_checklist_parser.add_argument("names", nargs="*", help="Optional tool names to toggle directly")
    tool_checklist_parser.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect")
    tool_checklist_parser.add_argument("-C", "--context", help="Specific shell context to inspect")


    zsh_parser = subparsers.add_parser("zsh", help="Zsh/Zinit helper commands")
    zsh_subparsers = zsh_parser.add_subparsers(dest="zsh_command", help="Zsh subcommands")

    zsh_render_parser = zsh_subparsers.add_parser("render", help="Render zsh and zinit generated files")
    zsh_render_parser.add_argument("-H", "--for-host", dest="host", help="Specific host to render for (default: current host)")
    zsh_render_parser.add_argument("-C", "--context", help="Specific shell context to render/inspect")
    zsh_render_parser.add_argument("-d", "--dry-run", action="store_true", help="Print what would be written without writing")
    zsh_render_parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")

    zsh_doctor_parser = zsh_subparsers.add_parser("doctor", help="Validate zsh/zinit setup")
    zsh_doctor_parser.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect (default: current host)")
    zsh_doctor_parser.add_argument("-C", "--context", help="Specific shell context to inspect")

    zsh_order_parser = zsh_subparsers.add_parser("source-order", help="Show final zsh source order")
    zsh_order_parser.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect (default: current host)")
    zsh_order_parser.add_argument("-C", "--context", help="Specific shell context to inspect")

    zsh_files_parser = zsh_subparsers.add_parser("files", help="Show managed zsh source files and targets")
    zsh_files_parser.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect (default: current host)")
    zsh_files_parser.add_argument("-C", "--context", help="Specific shell context to inspect")

    zsh_missing_parser = zsh_subparsers.add_parser("missing", help="Show managed zsh source files whose rendered targets are missing")
    zsh_missing_parser.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect (default: current host)")
    zsh_missing_parser.add_argument("-C", "--context", help="Specific shell context to inspect")

    zsh_unused_parser = zsh_subparsers.add_parser("unused", help="Show configured zsh items inactive for the selected host/context")
    zsh_unused_parser.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect (default: current host)")
    zsh_unused_parser.add_argument("-C", "--context", help="Specific shell context to inspect")

    zsh_overrides_parser = zsh_subparsers.add_parser("overrides", help="Show host-specific zsh file target overrides")
    zsh_overrides_parser.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect (default: current host)")
    zsh_overrides_parser.add_argument("-C", "--context", help="Specific shell context to inspect")

    zsh_phases_parser = zsh_subparsers.add_parser("phases", help="Show zsh phase counts")
    zsh_phases_parser.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect (default: current host)")
    zsh_phases_parser.add_argument("-C", "--context", help="Specific shell context to inspect")

    zsh_why_parser = zsh_subparsers.add_parser("why", help="Explain why a zsh file, target, or plugin is loaded")
    zsh_why_parser.add_argument("item", help="Logical file name, target path, or plugin name")
    zsh_why_parser.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect (default: current host)")
    zsh_why_parser.add_argument("-C", "--context", help="Specific shell context to inspect")

    zsh_trace_parser = zsh_subparsers.add_parser("trace", help="Show the resolved startup trace")
    zsh_trace_parser.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect (default: current host)")
    zsh_trace_parser.add_argument("-C", "--context", help="Specific shell context to inspect")

    zsh_sources_parser = zsh_subparsers.add_parser("sources", help="Manage sourced shell fragment order")
    zsh_sources_subparsers = zsh_sources_parser.add_subparsers(dest="zsh_sources_command", help="Sources commands")
    zsh_sources_list = zsh_sources_subparsers.add_parser("list", help="List resolved source entries")
    zsh_sources_list.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect")
    zsh_sources_list.add_argument("-C", "--context", help="Specific shell context to inspect")
    zsh_sources_why = zsh_sources_subparsers.add_parser("why", help="Explain a source entry")
    zsh_sources_why.add_argument("item", help="Logical source name")
    zsh_sources_why.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect")
    zsh_sources_why.add_argument("-C", "--context", help="Specific shell context to inspect")
    for common in ("order", "phase"):
        parser_item = zsh_sources_subparsers.add_parser(common, help=f"Set source {common}")
        parser_item.add_argument("item", help="Logical source name")
        if common == "order":
            parser_item.add_argument("order", type=int, help="Order value")
        else:
            parser_item.add_argument("phase", choices=("pre_init", "init", "post_init", "completion"))
        parser_item.add_argument("--common", action="store_true", help="Operate on common scope")
        parser_item.add_argument("--for-host", dest="scope_host", help="Operate on host scope")
    zsh_sources_move = zsh_sources_subparsers.add_parser("move", help="Move a source before or after another")
    zsh_sources_move.add_argument("item", help="Logical source name")
    zsh_sources_move.add_argument("--before", help="Move before another source")
    zsh_sources_move.add_argument("--after", help="Move after another source")
    zsh_sources_move.add_argument("--common", action="store_true", help="Operate on common scope")
    zsh_sources_move.add_argument("--for-host", dest="scope_host", help="Operate on host scope")
    zsh_sources_normalize = zsh_sources_subparsers.add_parser("normalize", help="Normalize source order values")
    zsh_sources_normalize.add_argument("--write-filename-prefixes", action="store_true", help="Rename source files to match normalized order")

    zsh_startup_parser = zsh_subparsers.add_parser("startup", help="Startup planning and diagnostics")
    zsh_startup_subparsers = zsh_startup_parser.add_subparsers(dest="zsh_startup_command", help="Startup commands")
    zsh_startup_plan = zsh_startup_subparsers.add_parser("plan", help="Show the resolved startup plan")
    zsh_startup_plan.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect (default: current host)")
    zsh_startup_plan.add_argument("-C", "--context", help="Specific shell context to inspect")
    zsh_startup_doctor = zsh_startup_subparsers.add_parser("doctor", help="Diagnose startup issues")
    zsh_startup_doctor.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect (default: current host)")
    zsh_startup_doctor.add_argument("-C", "--context", help="Specific shell context to inspect")
    zsh_startup_trace = zsh_startup_subparsers.add_parser("trace", help="Show the resolved startup trace")
    zsh_startup_trace.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect (default: current host)")
    zsh_startup_trace.add_argument("-C", "--context", help="Specific shell context to inspect")
    zsh_startup_why = zsh_startup_subparsers.add_parser("why", help="Explain why a startup item is present")
    zsh_startup_why.add_argument("item", help="Logical file name, target path, or plugin name")
    zsh_startup_why.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect (default: current host)")
    zsh_startup_why.add_argument("-C", "--context", help="Specific shell context to inspect")

    zsh_mode_parser = zsh_subparsers.add_parser("mode", help="Manage zsh plugin resolution mode")
    zsh_mode_subparsers = zsh_mode_parser.add_subparsers(dest="zsh_mode_command", help="Mode commands")
    zsh_mode_set = zsh_mode_subparsers.add_parser("set", help="Set manifest mode")
    zsh_mode_set.add_argument("mode", choices=("groups", "individual"))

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
    zsh_completion_doctor.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect (default: current host)")
    zsh_completion_doctor.add_argument("-C", "--context", help="Specific shell context to inspect")
    zsh_completion_candidates = zsh_completion_subparsers.add_parser("candidates", help=argparse.SUPPRESS)
    zsh_completion_candidates.add_argument("context", help=argparse.SUPPRESS)
    zsh_completion_candidates.add_argument("query", nargs="?", help=argparse.SUPPRESS)

    zsh_plugins_parser = zsh_subparsers.add_parser("plugins", help="Manage zinit plugins")
    zsh_plugins_subparsers = zsh_plugins_parser.add_subparsers(dest="zsh_plugins_command", help="Plugin commands")

    zsh_plugins_list = zsh_plugins_subparsers.add_parser("list", help="List configured plugins")
    zsh_plugins_list.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect")
    zsh_plugins_list.add_argument("-C", "--context", help="Specific shell context to inspect")

    for plugin_command in ("enable", "disable", "toggle", "remove"):
        plugin_parser = zsh_plugins_subparsers.add_parser(plugin_command, help=f"{plugin_command.title()} a plugin")
        plugin_parser.add_argument("plugin", nargs="?", help="Plugin name to change")
        plugin_parser.add_argument("-g", "--group", help="Plugin group for disambiguation")
        plugin_parser.add_argument("-H", "--for-host", dest="host", help="Apply the change for a specific host via exclude_hosts")
        plugin_parser.add_argument("--pattern", help="Apply the change to all plugins matching a shell-style pattern")

    zsh_plugins_add = zsh_plugins_subparsers.add_parser("add", help="Add a plugin")
    zsh_plugins_add.add_argument("plugin", nargs="?", help="Plugin name to add")
    zsh_plugins_add.add_argument("-g", "--group", help="Destination plugin group")
    zsh_plugins_add.add_argument("--phase", choices=("pre_init", "init", "post_init", "completion"), help="Plugin phase override")
    zsh_plugins_add.add_argument("-H", "--for-host", dest="host", help="Limit plugin to a specific host via only_hosts")
    zsh_plugins_add.add_argument("--order", type=int, help="Explicit plugin order")
    zsh_plugins_add.add_argument("--before", help="Insert before another plugin")
    zsh_plugins_add.add_argument("--after", help="Insert after another plugin")
    zsh_plugins_add.add_argument("--interactive", action="store_true", help="Prompt for plugin details interactively")

    zsh_plugins_checklist = zsh_plugins_subparsers.add_parser("checklist", help="Toggle multiple plugins from an fzf checklist")
    zsh_plugins_checklist.add_argument("plugins", nargs="*", help="Optional plugin names to toggle directly")
    zsh_plugins_checklist.add_argument("-H", "--for-host", dest="host", help="Inspect plugin activity for a specific host")
    zsh_plugins_checklist.add_argument("-C", "--context", help="Inspect plugin activity for a specific shell context")

    zsh_plugins_move = zsh_plugins_subparsers.add_parser("move", help="Move a plugin to another group")
    zsh_plugins_move.add_argument("plugin", help="Plugin name to move")
    zsh_plugins_move.add_argument("destination_group", nargs="?", help="Destination group name")
    zsh_plugins_move.add_argument("-g", "--group", help="Source group for disambiguation")
    zsh_plugins_move.add_argument("--before", help="Insert before another plugin")
    zsh_plugins_move.add_argument("--after", help="Insert after another plugin")

    zsh_plugins_order = zsh_plugins_subparsers.add_parser("order", help="Set a plugin order")
    zsh_plugins_order.add_argument("plugin", help="Plugin name")
    zsh_plugins_order.add_argument("order", type=int, help="Numeric plugin order")
    zsh_plugins_order.add_argument("-g", "--group", help="Plugin group for disambiguation")

    zsh_plugins_why = zsh_plugins_subparsers.add_parser("why", help="Explain plugin resolution")
    zsh_plugins_why.add_argument("plugin", help="Plugin name")
    zsh_plugins_why.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect")
    zsh_plugins_why.add_argument("-C", "--context", help="Specific shell context to inspect")

    zsh_plugins_lucid = zsh_plugins_subparsers.add_parser("lucid", help="Set a plugin zinit lucid flag")
    zsh_plugins_lucid.add_argument("plugin", help="Plugin name")
    zsh_plugins_lucid.add_argument("state", choices=("on", "off"))
    zsh_plugins_lucid.add_argument("-g", "--group", help="Plugin group for disambiguation")

    zsh_plugins_lazy = zsh_plugins_subparsers.add_parser("lazy", help="Set a plugin zinit wait value")
    zsh_plugins_lazy.add_argument("plugin", help="Plugin name")
    zsh_plugins_lazy.add_argument("wait", type=int, help="zinit wait value")
    zsh_plugins_lazy.add_argument("-g", "--group", help="Plugin group for disambiguation")

    zsh_plugins_phase = zsh_plugins_subparsers.add_parser("phase", help="Set a plugin phase")
    zsh_plugins_phase.add_argument("plugin", help="Plugin name")
    zsh_plugins_phase.add_argument("phase", choices=("pre_init", "init", "post_init", "completion"))
    zsh_plugins_phase.add_argument("-g", "--group", help="Plugin group for disambiguation")

    zsh_groups_parser = zsh_subparsers.add_parser("groups", help="Manage plugin groups")
    zsh_groups_subparsers = zsh_groups_parser.add_subparsers(dest="zsh_groups_command", help="Group commands")

    zsh_groups_list = zsh_groups_subparsers.add_parser("list", help="List configured groups")
    zsh_groups_list.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect")
    zsh_groups_list.add_argument("-C", "--context", help="Specific shell context to inspect")

    for group_command in ("enable", "disable", "toggle", "remove"):
        group_parser = zsh_groups_subparsers.add_parser(group_command, help=f"{group_command.title()} a group")
        group_parser.add_argument("group", nargs="?", help="Group name to change")
        group_parser.add_argument("-H", "--for-host", dest="host", help="Apply the toggle for a specific host via exclude_hosts")

    zsh_groups_add = zsh_groups_subparsers.add_parser("add", help="Add a group")
    zsh_groups_add.add_argument("group", nargs="?", help="Group name to add")
    zsh_groups_add.add_argument("--phase", choices=("pre_init", "init", "post_init", "completion"), help="Default phase for group plugins")
    zsh_groups_add.add_argument("--description", help="Optional group description")
    zsh_groups_add.add_argument("--order", type=int, help="Group ordering number")
    zsh_groups_add.add_argument("--interactive", action="store_true", help="Prompt for group details interactively")

    zsh_groups_checklist = zsh_groups_subparsers.add_parser("checklist", help="Toggle multiple groups from an fzf checklist")
    zsh_groups_checklist.add_argument("groups", nargs="*", help="Optional group names to toggle directly")
    zsh_groups_checklist.add_argument("-H", "--for-host", dest="host", help="Inspect group activity for a specific host")
    zsh_groups_checklist.add_argument("-C", "--context", help="Inspect group activity for a specific shell context")

    zsh_groups_rename = zsh_groups_subparsers.add_parser("rename", help="Rename a group")
    zsh_groups_rename.add_argument("group", help="Current group name")
    zsh_groups_rename.add_argument("new_name", help="New group name")

    zsh_groups_order = zsh_groups_subparsers.add_parser("order", help="Set a group order")
    zsh_groups_order.add_argument("group", help="Group name")
    zsh_groups_order.add_argument("order", type=int, help="Numeric group order")

    zsh_groups_why = zsh_groups_subparsers.add_parser("why", help="Explain group resolution")
    zsh_groups_why.add_argument("group", help="Group name")
    zsh_groups_why.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect")
    zsh_groups_why.add_argument("-C", "--context", help="Specific shell context to inspect")

    zsh_zinit_parser = zsh_subparsers.add_parser("zinit", help="Explicit zinit inspection helpers")
    zsh_zinit_subparsers = zsh_zinit_parser.add_subparsers(dest="zsh_zinit_command", help="Zinit commands")
    zsh_zinit_doctor = zsh_zinit_subparsers.add_parser("doctor", help="Validate zinit/plugin manifest setup")
    zsh_zinit_doctor.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect (default: current host)")
    zsh_zinit_doctor.add_argument("-C", "--context", help="Specific shell context to inspect")
    zsh_zinit_order = zsh_zinit_subparsers.add_parser("order", help="Show plugin load order only")
    zsh_zinit_order.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect (default: current host)")
    zsh_zinit_order.add_argument("-C", "--context", help="Specific shell context to inspect")
    zsh_zinit_blocks = zsh_zinit_subparsers.add_parser("blocks", help="Show generated zinit blocks by phase")
    zsh_zinit_blocks.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect (default: current host)")
    zsh_zinit_blocks.add_argument("-C", "--context", help="Specific shell context to inspect")
    zsh_zinit_why = zsh_zinit_subparsers.add_parser("why", help="Explain why a plugin is loaded")
    zsh_zinit_why.add_argument("plugin", help="Plugin name")
    zsh_zinit_why.add_argument("-H", "--for-host", dest="host", help="Specific host to inspect (default: current host)")
    zsh_zinit_why.add_argument("-C", "--context", help="Specific shell context to inspect")
    zsh_zinit_subparsers.add_parser("completions", help="Show completion-related zinit plugins")


    generate_parser = subparsers.add_parser("generate", help="Generate manifests and active shell output")
    generate_parser.add_argument("-H", "--for-host", help="Generate active output for this host")
    generate_parser.add_argument("-a", "--all-hosts", action="store_true", help="Regenerate compatibility sourcing files for all enabled hosts")
    generate_parser.add_argument("-v", "--verbose", "-V", action="store_true", help="Verbose output")
    generate_parser.add_argument("-q", "--quiet", action="store_true", help="No output at all")
    generate_parser.add_argument("-d", "--dry-run", action="store_true", help="Print what would be done without doing it")
    generate_parser.add_argument("-r", "--refresh", action="store_true", help="Regenerate even when no input changes are detected")
    generate_parser.add_argument("-D", "--delete-generated", action="store_true", help="Delete existing generated shell files before regenerating")

    apply_parser = subparsers.add_parser("apply", help="Generate and apply the selected local host")
    apply_parser.add_argument("-H", "--for-host", help="Apply the selected host to the current HOME")
    apply_parser.add_argument("-v", "--verbose", "-V", action="store_true", help="Verbose output")
    apply_parser.add_argument("-q", "--quiet", action="store_true", help="No output at all")
    apply_parser.add_argument("-d", "--dry-run", action="store_true", help="Print what would be done without doing it")
    apply_parser.add_argument("-r", "--refresh", action="store_true", help="Regenerate even when no input changes are detected")
    apply_parser.add_argument("-f", "--force", action="store_true", help="Back up and replace unmanaged existing targets")


    # Symlinks subcommand
    symlinks_parser = subparsers.add_parser("symlinks", help="Create symlinks from config")
    symlinks_subparsers = symlinks_parser.add_subparsers(dest="symlinks_command", help="Symlinks subcommands")

    # Symlinks info subcommand
    symlinks_info_parser = symlinks_subparsers.add_parser("info", help="Show current created symlinks and their status")

    # Symlinks create subcommand
    symlinks_create_parser = symlinks_subparsers.add_parser("create", help="Create symlinks")
    symlinks_create_parser.add_argument(
        "-H", "--for-host",
        dest="host",
        help="Specific host to create symlinks for (default: current host)"
    )
    symlinks_create_parser.add_argument(
        "-a", "--all-hosts",
        dest="all",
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
        "-H", "--for-host",
        dest="host",
        help="Specific host to sync to (default: current host)"
    )
    rsync_sync_parser.add_argument(
        "-a", "--all-hosts",
        dest="all",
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
        "-H", "--for-host",
        dest="host",
        help="Specific host to execute on (default: current host)"
    )
    rsync_exec_parser.add_argument(
        "-a", "--all-hosts",
        dest="all",
        action="store_true",
        help="Execute on all hosts"
    )
    rsync_exec_parser.add_argument(
        "-c", "--command",
        dest="remote_command",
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
    git_push_parser.add_argument(
        "--auto-add",
        dest="auto_add",
        action="store_true",
        help="Run git add . before pushing"
    )
    git_push_parser.add_argument(
        "-a", "--all-hosts",
        dest="all",
        action="store_true",
        help="Run dotcli git pull on enabled non-chroot hosts after a successful push"
    )

    # Git pull subcommand
    git_pull_parser = git_subparsers.add_parser("pull", help="Pull changes from the remote git repository")
    git_pull_parser.add_argument(
        "-a", "--all-hosts",
        dest="all",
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
        details = host_detection_details()
        current_host = details["resolved_host"]
        dotfiles_dir = DOTFILES_DIR
        host_folder = dotfiles_dir / current_host

        table = Table(title="Host Information")
        table.add_column("Property", style="bold")
        table.add_column("Value")

        table.add_row("Resolved Host", current_host)
        table.add_row("Detection Reason", str(details["reason"]))
        table.add_row("DOTCLI_HOST", str(details["env_override_raw"] or "<unset>"))
        table.add_row("HOSTNAME", str(details["hostname_env_raw"] or "<unset>"))
        table.add_row("hostname(1)", str(details["hostname_cmd_raw"] or "<unset>"))
        table.add_row("TERMUX_VERSION", str(details["termux_version"] or "<unset>"))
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

    elif args.command == "config":
        sub = getattr(args, "config_command", None)
        if sub == "split-dotclirc":
            result = split_dotclirc(force=bool(getattr(args, "force", False)), path=Path(config_file()), legacy_paths=legacy_config_files())
            console.print(f"[green]Split dotclirc[/green] {result['fragments_dir']}")
            console.print(f"[cyan]Wrote[/cyan] {len(result['written'])} fragment(s), {result['host_count']} host(s)")
            console.print(f"[cyan]Removed[/cyan] {result['legacy_path']}")
            return
        parser.print_help()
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
                console.print(f"[green]Would write[/green] {dotclirc_dir(config_path) / 'hosts' / f'{host_name}.yaml'} with the minimal host block")
                _print_host_scaffold_result(scaffold_result, dry_run=True)
                return
            dump_yaml(hosts_path, hosts_data)
            fragment_path = save_dotclirc_fragment(config_data, "host", host_name, config_path)
            console.print(f"[green]Registered host[/green] {host_name}")
            if getattr(args, "verbose", False):
                console.print(f"[cyan]Updated[/cyan] {hosts_path}")
                console.print(f"[cyan]Updated[/cyan] {fragment_path}")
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
            if dotclirc_fragments_exist(config_path):
                removed_fragment = remove_dotclirc_host_fragment(host_name, config_path)
            else:
                save_dotclirc(config_data, config_path)
                removed_fragment = dotclirc_dir(config_path) / "hosts" / f"{host_name}.yaml"
            console.print(f"[green]Removed host registration[/green] {host_name}")
            console.print(f"[cyan]Removed dotclirc host fragment[/cyan] {removed_fragment}")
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

    elif args.command == "generate":
        generate_main(args)
        return

    elif args.command == "apply":
        apply_main(args)
        return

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

    elif args.command in {"alias", "env", "function"}:
        command_name = args.command
        title_map = {"alias": "Aliases", "env": "Environment Variables", "function": "Functions"}
        runtime = _resolve_cli_runtime(getattr(args, "host", None), getattr(args, "context", None))
        host_name = runtime["host"]
        context_name = runtime["context"]
        sub = getattr(args, f"{command_name}_command", None) or "list"
        row_fn = {"alias": alias_rows, "env": env_rows, "function": function_rows}[command_name]
        doctor_fn = {"alias": alias_doctor, "env": env_doctor, "function": function_doctor}[command_name]
        inventory_fn = {"alias": alias_inventory, "env": env_inventory, "function": function_inventory}[command_name]
        manifest_path = manifest_path_for_kind(command_name)
        if sub == "list":
            rows = row_fn(host_name, context_name)
            _render_table(
                f"{title_map[command_name]} ({host_name}:{context_name})",
                [
                    {"header": "Name", "key": "name", "style": "cyan"},
                    {"header": "Scope", "key": "scope", "no_wrap": True},
                    {"header": "Host", "key": "host", "no_wrap": True},
                    {"header": "Enabled", "render": lambda row: "on" if row.get("enabled", True) else "off", "no_wrap": True},
                    {"header": "Active", "render": lambda row: "yes" if row.get("active_for_runtime", False) else "no", "no_wrap": True},
                    {"header": "Details", "render": (lambda row: row.get("value", "")) if command_name == "alias" else (lambda row: ("secret:" + row.get("secret_ref", "")) if row.get("is_secret") else row.get("value", "")) if command_name == "env" else (lambda row: row.get("body", "").splitlines()[0] if row.get("body") else ""), "overflow": "ellipsis"},
                ],
                rows,
                narrow_headers={"Name", "Enabled", "Active", "Details"},
            )
            return
        if sub == "show":
            args.name = _pick_or_prompt_name(args.name, prompt_label=f"{command_name}", options=shell_asset_names(command_name), input_prompt=f"Enter {command_name} name: ")
            if not args.name:
                console.print(f"[yellow]No {command_name} selected[/yellow]")
                return
            info = _guarded(show_shell_asset, command_name, args.name)
            entry = info["entry"]
            if command_name == "env" and entry.get("secret_ref"):
                entry = dict(entry)
                entry.pop("value", None)
            _render_kv_table(f"{command_name.title()}: {args.name}", list(entry.items()))
            return
        if sub == "add":
            args.name = _pick_or_prompt_name(args.name, prompt_label=f"{command_name} name", input_prompt=f"Enter {command_name} name: ")
            if not args.name:
                console.print(f"[yellow]{command_name.title()} add cancelled[/yellow]")
                return
            if sub == "add" and getattr(args, "scope", "common") == "host" and not getattr(args, "host", None):
                args.host = host_name
            if sub == "add" and command_name in {"alias", "env"} and not getattr(args, "value", "") and not getattr(args, "secret", False):
                args.value = input(f"Enter {command_name} value: ").strip()
            if sub == "add" and command_name == "function" and not getattr(args, "body", ""):
                args.body = input("Enter function body (single line starter): ").strip()
            result = _guarded(
                add_shell_asset,
                command_name,
                args.name,
                value=getattr(args, "value", ""),
                body=getattr(args, "body", ""),
                scope=getattr(args, "scope", "common"),
                host=host_name if getattr(args, "scope", "common") == "host" else getattr(args, "host", None),
                description=getattr(args, "description", ""),
                tags=list(getattr(args, "tags", []) or []),
                contexts=list(getattr(args, "contexts", []) or []),
                secret=bool(getattr(args, "secret", False)),
                secret_ref=getattr(args, "secret_ref", None),
            )
            _edit_shell_asset_entry(command_name, result["key"])
            render_zsh(host_name, dry_run=False, context=context_name)
            console.print(f"[green]Added {command_name}[/green] {result['name']}")
            return
        if sub == "edit":
            selected_name = _pick_or_prompt_name(getattr(args, "name", None), prompt_label=f"{command_name}", options=shell_asset_names(command_name), input_prompt=f"Enter {command_name} name: ")
            if selected_name:
                result = _guarded(_edit_shell_asset_entry, command_name, selected_name)
                render_zsh(host_name, dry_run=False, context=context_name)
                console.print(f"[green]Updated {command_name}[/green] {result['name']}")
            else:
                _open_in_editor(manifest_path)
            return
        if sub == "remove":
            args.name = _pick_or_prompt_name(args.name, prompt_label=f"{command_name}", options=shell_asset_names(command_name), input_prompt=f"Enter {command_name} name: ")
            if not args.name:
                console.print(f"[yellow]No {command_name} selected[/yellow]")
                return
            result = _guarded(remove_shell_asset, command_name, args.name)
            render_zsh(host_name, dry_run=False, context=context_name)
            console.print(f"[green]Removed {command_name}[/green] {result['name']}")
            return
        if sub == "move":
            args.name = _pick_or_prompt_name(args.name, prompt_label=f"{command_name}", options=shell_asset_names(command_name), input_prompt=f"Enter {command_name} name: ")
            if not args.name:
                console.print(f"[yellow]No {command_name} selected[/yellow]")
                return
            if not getattr(args, "to", None):
                args.to = run_fzf(["common", "host"], f"Move {command_name} to scope: ")
            if not args.to:
                console.print(f"[yellow]{command_name.title()} move cancelled[/yellow]")
                return
            result = _guarded(move_shell_asset, command_name, args.name, scope=args.to, host=host_name if args.to == "host" else getattr(args, "host", None))
            render_zsh(host_name, dry_run=False, context=context_name)
            console.print(f"[green]Moved {command_name}[/green] {result['name']}")
            return
        if sub == "rename":
            args.name = _pick_or_prompt_name(args.name, prompt_label=f"{command_name}", options=shell_asset_names(command_name), input_prompt=f"Enter {command_name} name: ")
            if not args.name:
                console.print(f"[yellow]No {command_name} selected[/yellow]")
                return
            if not getattr(args, "new_name", None):
                args.new_name = input(f"Enter new {command_name} name: ").strip()
            if not args.new_name:
                console.print(f"[yellow]{command_name.title()} rename cancelled[/yellow]")
                return
            result = _guarded(rename_shell_asset, command_name, args.name, args.new_name)
            render_zsh(host_name, dry_run=False, context=context_name)
            console.print(f"[green]Renamed {command_name}[/green] {args.name} -> {result['name']}")
            return
        if sub in {"enable", "disable", "toggle"}:
            args.name = _pick_or_prompt_name(args.name, prompt_label=f"{command_name}", options=shell_asset_names(command_name), input_prompt=f"Enter {command_name} name: ")
            if not args.name:
                console.print(f"[yellow]No {command_name} selected[/yellow]")
                return
            result = _guarded(set_shell_asset_enabled, command_name, args.name, enabled=(sub == "enable") if sub != "toggle" else None, toggle=(sub == "toggle"))
            render_zsh(host_name, dry_run=False, context=context_name)
            console.print(f"[green]Updated {command_name}[/green] {result['name']} enabled={result['enabled']}")
            return
        if sub == "doctor":
            rows = doctor_fn(host_name, context_name)
            _render_table(
                f"{command_name.title()} Doctor ({host_name}:{context_name})",
                [
                    {"header": "Name", "key": "name", "style": "cyan"},
                    {"header": "Scope", "key": "scope", "no_wrap": True},
                    {"header": "Host", "key": "host", "no_wrap": True},
                    {"header": "Problems", "render": lambda row: ", ".join(row["problems"]) or "ok", "overflow": "fold"},
                ],
                rows,
                narrow_headers={"Name", "Problems"},
            )
            return
        if sub == "inventory":
            rows = inventory_fn()
            _render_table(
                f"{command_name.title()} Inventory",
                [
                    {"header": "Scope", "key": "scope", "no_wrap": True},
                    {"header": "Host", "key": "host", "no_wrap": True},
                    {"header": "Path", "render": lambda row: str(row.get("path", "")), "overflow": "ellipsis"},
                    {"header": "Leftover", "render": lambda row: row.get("leftover", ""), "overflow": "fold"},
                ],
                rows,
                narrow_headers={"Scope", "Host", "Leftover"},
            )
            return
        if sub == "checklist":
            names = list(getattr(args, "names", []) or [])
            if not names:
                rows = row_fn(host_name, context_name)
                options, mapping = _checklist_options(rows, "name")
                names = [mapping[item] for item in run_fzf_multi(options, f"Toggle {command_name}s (TAB to select): ") if item in mapping]
            for name in names:
                set_shell_asset_enabled(command_name, name, toggle=True)
            render_zsh(host_name, dry_run=False, context=context_name)
            console.print(f"[green]Toggled {command_name}s[/green] count={len(names)}")
            return
        {"alias": alias_parser, "env": env_parser, "function": function_parser}[command_name].print_help()
        return

    elif args.command == "completion":
        runtime = _resolve_cli_runtime(getattr(args, "host", None), getattr(args, "context", None))
        host_name = runtime["host"]
        context_name = runtime["context"]
        sub = getattr(args, "completion_command", None) or "list"
        if sub == "list":
            rows = managed_completion_rows(scope=getattr(args, "scope", None), host=host_name, context=context_name)
            _render_table(
                f"Managed Completions ({host_name}:{context_name})",
                [
                    {"header": "Name", "key": "name", "style": "cyan"},
                    {"header": "Target", "key": "target_name", "no_wrap": True},
                    {"header": "Scope", "key": "scope", "no_wrap": True},
                    {"header": "Host", "key": "host", "no_wrap": True},
                    {"header": "Enabled", "render": lambda row: "on" if row.get("enabled", True) else "off", "no_wrap": True},
                    {"header": "Kind", "key": "kind", "no_wrap": True},
                    {"header": "Binary", "key": "binary", "no_wrap": True},
                ],
                rows,
                narrow_headers={"Name", "Target", "Enabled", "Kind"},
            )
            return
        if sub == "show":
            args.name = _pick_or_prompt_name(args.name, prompt_label="completion", options=completion_names(), input_prompt="Enter completion name: ")
            if not args.name:
                console.print("[yellow]No completion selected[/yellow]")
                return
            row = _guarded(show_completion, args.name)["row"]
            _render_kv_table(f"Completion: {args.name}", list(row.items()))
            return
        if sub == "add":
            args.name = _pick_or_prompt_name(args.name, prompt_label="completion name", input_prompt="Enter completion name: ")
            if not args.name:
                console.print("[yellow]Completion add cancelled[/yellow]")
                return
            if not getattr(args, "target_name", None):
                args.target_name = input("Enter command target name: ").strip()
            if not args.target_name:
                console.print("[yellow]Completion add cancelled[/yellow]")
                return
            result = _guarded(
                add_completion,
                args.name,
                target_name=args.target_name,
                scope=args.scope,
                host=host_name if args.scope == "host" else getattr(args, "host", None),
                kind=args.kind,
                description=getattr(args, "description", ""),
                tags=list(getattr(args, "tags", []) or []),
                generated_by=getattr(args, "generated_by", "") or "",
                binary=getattr(args, "binary", None),
                aliases=list(getattr(args, "aliases", []) or []),
                contexts=list(getattr(args, "contexts", []) or []),
            )
            _open_in_editor(result["path"])
            console.print(f"[green]Added completion[/green] {result['name']} -> {result['path']}")
            return
        if sub == "edit":
            args.name = _pick_or_prompt_name(args.name, prompt_label="completion", options=completion_names(), input_prompt="Enter completion name: ")
            if not args.name:
                console.print("[yellow]No completion selected[/yellow]")
                return
            for path in _guarded(edit_completion_targets, args.name):
                _open_in_editor(path)
            return
        if sub == "remove":
            args.name = _pick_or_prompt_name(args.name, prompt_label="completion", options=completion_names(), input_prompt="Enter completion name: ")
            if not args.name:
                console.print("[yellow]No completion selected[/yellow]")
                return
            result = _guarded(remove_completion, args.name)
            console.print(f"[green]Removed completion[/green] {result['name']}")
            return
        if sub == "move":
            args.name = _pick_or_prompt_name(args.name, prompt_label="completion", options=completion_names(), input_prompt="Enter completion name: ")
            if not args.name:
                console.print("[yellow]No completion selected[/yellow]")
                return
            if not getattr(args, "to", None):
                args.to = run_fzf(["common", "host"], "Move completion to scope: ")
            if not args.to:
                console.print("[yellow]Completion move cancelled[/yellow]")
                return
            result = _guarded(move_completion, args.name, scope=args.to, host=host_name if args.to == "host" else getattr(args, "host", None))
            console.print(f"[green]Moved completion[/green] {result['name']} -> {result['scope']} {result['host']}")
            return
        if sub == "rename":
            args.name = _pick_or_prompt_name(args.name, prompt_label="completion", options=completion_names(), input_prompt="Enter completion name: ")
            if not args.name:
                console.print("[yellow]No completion selected[/yellow]")
                return
            if not getattr(args, "new_name", None):
                args.new_name = input("Enter new completion name: ").strip()
            if not args.new_name:
                console.print("[yellow]Completion rename cancelled[/yellow]")
                return
            result = _guarded(rename_completion, args.name, args.new_name)
            console.print(f"[green]Renamed completion[/green] {result['name']} -> {result['new_name']}")
            return
        if sub in {"enable", "disable", "toggle"}:
            args.name = _pick_or_prompt_name(args.name, prompt_label="completion", options=completion_names(), input_prompt="Enter completion name: ")
            if not args.name:
                console.print("[yellow]No completion selected[/yellow]")
                return
            if sub == "toggle":
                result = _guarded(set_completion_enabled, args.name, toggle=True)
            elif sub == "enable":
                result = _guarded(set_completion_enabled, args.name, enabled=True)
            else:
                result = _guarded(set_completion_enabled, args.name, enabled=False)
            console.print(f"[green]Updated completion[/green] {result['name']} enabled={result['enabled']}")
            return
        if sub == "generate":
            args.name = _pick_or_prompt_name(args.name, prompt_label="completion", options=completion_names(), input_prompt="Enter completion name: ")
            if not args.name:
                console.print("[yellow]No completion selected[/yellow]")
                return
            result = _guarded(generate_managed_completion, args.name)
            console.print(f"[green]Generated completion[/green] {result['name']} -> {result['path']}")
            return
        if sub == "doctor":
            issues = managed_completion_doctor(getattr(args, "name", None), host=host_name, context=context_name)
            _render_table(
                f"Completion Doctor ({host_name}:{context_name})",
                [
                    {"header": "Name", "key": "name", "style": "cyan"},
                    {"header": "Target", "key": "target_name", "no_wrap": True},
                    {"header": "Binary", "key": "binary", "no_wrap": True},
                    {"header": "Problems", "render": lambda row: ", ".join(row["problems"]) or "ok", "overflow": "fold"},
                ],
                issues,
                narrow_headers={"Name", "Target", "Problems"},
            )
            return
        if sub == "inventory":
            rows = completion_inventory(scope=getattr(args, "scope", None), host=host_name)
            _render_table(
                "Completion Inventory",
                [
                    {"header": "Kind", "key": "kind", "no_wrap": True},
                    {"header": "Name", "key": "name", "style": "cyan"},
                    {"header": "Scope", "key": "scope", "no_wrap": True},
                    {"header": "Host", "key": "host", "no_wrap": True},
                    {"header": "Path", "render": lambda row: str(row["path"]), "overflow": "ellipsis"},
                ],
                rows,
                narrow_headers={"Kind", "Name", "Path"},
            )
            return
        if sub == "checklist":
            names = list(getattr(args, "names", []) or [])
            if not names:
                rows = managed_completion_rows(scope=getattr(args, "scope", None), host=host_name, context=context_name)
                options, mapping = _checklist_options(rows, "name")
                names = [mapping[item] for item in run_fzf_multi(options, "Toggle completions (TAB to select): ") if item in mapping]
            for name in names:
                set_completion_enabled(name, toggle=True)
            console.print(f"[green]Toggled completions[/green] count={len(names)}")
            return
        completion_parser.print_help()
        return

    elif args.command == "tool":
        runtime = _resolve_cli_runtime(getattr(args, "host", None), getattr(args, "context", None))
        host_name = runtime["host"]
        context_name = runtime["context"]
        sub = getattr(args, "tool_command", None) or "list"
        if sub == "list":
            _render_table(
                f"Tools ({host_name}:{context_name})",
                [
                    {"header": "Name", "key": "name", "style": "cyan"},
                    {"header": "Enabled", "render": lambda row: "on" if row.get("enabled", True) else "off", "no_wrap": True},
                    {"header": "Phase", "key": "phase", "no_wrap": True},
                    {"header": "Order", "render": lambda row: row["order"], "justify": "right", "no_wrap": True},
                    {"header": "Available", "render": lambda row: "yes" if row["available"] else "no", "no_wrap": True},
                    {"header": "Active", "render": lambda row: "yes" if row["active_for_host"] else "no", "no_wrap": True},
                ],
                tool_rows(host_name, context_name),
                narrow_headers={"Name", "Enabled", "Available", "Active"},
            )
            return
        if sub == "show":
            args.name = _pick_or_prompt_name(args.name, prompt_label="tool", options=[str(row["name"]) for row in tool_rows()], input_prompt="Enter tool name: ")
            if not args.name:
                console.print("[yellow]No tool selected[/yellow]")
                return
            info = _guarded(tool_show, args.name, host_name, context_name)
            _render_kv_table(f"Tool: {args.name}", list(info.items()))
            return
        if sub == "add":
            name = _pick_or_prompt_name(args.name, prompt_label="tool name", input_prompt="Enter tool name: ")
            if not name:
                console.print("[yellow]Tool add cancelled[/yellow]")
                return
            result = _guarded(add_tool, name)
            console.print(f"[green]Added tool[/green] {result['name']}")
            return
        if sub == "edit":
            _open_in_editor(Path(tools_file()))
            return
        if sub == "remove":
            args.name = _pick_or_prompt_name(args.name, prompt_label="tool", options=[str(row["name"]) for row in tool_rows()], input_prompt="Enter tool name: ")
            if not args.name:
                console.print("[yellow]No tool selected[/yellow]")
                return
            result = _guarded(remove_tool, args.name)
            console.print(f"[green]Removed tool[/green] {result['name']}")
            return
        if sub in {"enable", "disable", "toggle"}:
            args.name = _pick_or_prompt_name(args.name, prompt_label="tool", options=[str(row["name"]) for row in tool_rows()], input_prompt="Enter tool name: ")
            if not args.name:
                console.print("[yellow]No tool selected[/yellow]")
                return
            result = _guarded(set_tool_enabled, args.name, enabled=(sub == "enable") if sub != "toggle" else None, toggle=(sub == "toggle"), host=host_name, context=context_name)
            _guarded(sync_tool_init)
            console.print(f"[green]Updated tool[/green] {result['name']}")
            return
        if sub in {"install", "uninstall", "update"}:
            args.name = _pick_or_prompt_name(args.name, prompt_label="tool", options=[str(row["name"]) for row in tool_rows()], input_prompt="Enter tool name: ")
            if not args.name:
                console.print("[yellow]No tool selected[/yellow]")
                return
            result = _guarded(run_tool_lifecycle, args.name, sub)
            console.print(f"[green]Ran {sub}[/green] {result['name']}")
            return
        if sub == "doctor":
            rows = tool_doctor(getattr(args, "name", None), host_name, context_name)
            _render_table(
                f"Tool Doctor ({host_name}:{context_name})",
                [
                    {"header": "Name", "key": "name", "style": "cyan"},
                    {"header": "Available", "render": lambda row: "yes" if row["available"] else "no", "no_wrap": True},
                    {"header": "Active", "render": lambda row: "yes" if row["active_for_host"] else "no", "no_wrap": True},
                    {"header": "Problems", "render": lambda row: ", ".join(row["problems"]) or "ok", "overflow": "fold"},
                ],
                rows,
                narrow_headers={"Name", "Available", "Active", "Problems"},
            )
            return
        if sub == "check":
            _render_table(
                f"Tool Availability ({host_name}:{context_name})",
                [
                    {"header": "Name", "key": "name", "style": "cyan"},
                    {"header": "Available", "render": lambda row: "yes" if row["available"] else "no", "no_wrap": True},
                    {"header": "Active", "render": lambda row: "yes" if row["active_for_host"] else "no", "no_wrap": True},
                ],
                tool_rows(host_name, context_name),
                narrow_headers={"Name", "Available", "Active"},
            )
            return
        if sub == "sync-init":
            target = _guarded(sync_tool_init)
            console.print(f"[green]Generated[/green] {target}")
            return
        if sub == "checklist":
            names = list(getattr(args, "names", []) or [])
            if not names:
                rows = tool_rows(host_name, context_name)
                options, mapping = _checklist_options(rows, "name")
                names = [mapping[item] for item in run_fzf_multi(options, "Toggle tools (TAB to select): ") if item in mapping]
            for name in names:
                set_tool_enabled(name, toggle=True, host=host_name, context=context_name)
            sync_tool_init()
            console.print(f"[green]Toggled tools[/green] count={len(names)}")
            return
        tool_parser.print_help()
        return

    elif args.command == "zsh":
        runtime = _resolve_cli_runtime(getattr(args, "host", None), getattr(args, "context", None))
        host_name = runtime["host"]
        context_name = runtime["context"]
        if getattr(args, "zsh_command", None) == "render":
            render_kwargs = {"dry_run": getattr(args, "dry_run", False), "context": context_name}
            outputs = render_zsh(host_name, **render_kwargs)
            if getattr(args, "dry_run", False) or getattr(args, "verbose", False):
                for name, content in outputs.items():
                    console.print(f"[cyan]{name}[/cyan]")
                    console.print(content)
            return
        elif getattr(args, "zsh_command", None) == "doctor":
            issues = zsh_doctor(host_name, context_name)
            if not issues:
                console.print("[green]zsh/zinit checks passed[/green]")
            else:
                for issue in issues:
                    console.print(f"[yellow]{issue}[/yellow]")
            return
        elif getattr(args, "zsh_command", None) == "source-order":
            _render_table(
                f"Zsh Source Order ({host_name}:{context_name})",
                [
                    {"header": "Phase", "key": "phase", "no_wrap": True},
                    {"header": "Type", "key": "category", "no_wrap": True},
                    {"header": "Name", "key": "logical_name", "style": "cyan"},
                    {"header": "Group", "key": "group", "no_wrap": True},
                ],
                source_order(host_name, context_name),
                narrow_headers={"Phase", "Type", "Name"},
            )
            return
        elif getattr(args, "zsh_command", None) == "files":
            _render_table(
                f"Zsh Files ({host_name}:{context_name})",
                [
                    {"header": "Phase", "key": "phase", "no_wrap": True},
                    {"header": "Category", "key": "category", "no_wrap": True},
                    {"header": "Name", "key": "logical_name", "style": "cyan"},
                    {"header": "Target", "key": "target", "overflow": "ellipsis"},
                    {"header": "Exists", "render": lambda row: "yes" if row["exists"] else "no", "no_wrap": True},
                ],
                zsh_files(host_name, context_name),
                narrow_headers={"Phase", "Name", "Exists"},
            )
            return
        elif getattr(args, "zsh_command", None) == "missing":
            rows = zsh_missing(host_name, context_name)
            if not rows:
                console.print("[green]No managed zsh targets are missing[/green]")
                return
            _render_table(
                f"Missing Zsh Files ({host_name}:{context_name})",
                [
                    {"header": "Phase", "key": "phase", "no_wrap": True},
                    {"header": "Name", "key": "logical_name", "style": "cyan"},
                    {"header": "Target", "key": "target", "overflow": "ellipsis"},
                ],
                rows,
                narrow_headers={"Phase", "Name"},
            )
            return
        elif getattr(args, "zsh_command", None) == "unused":
            _render_table(
                f"Zsh Unused ({host_name}:{context_name})",
                [
                    {"header": "Kind", "key": "kind", "no_wrap": True},
                    {"header": "Name", "key": "name", "style": "cyan"},
                    {"header": "Phase", "key": "phase", "no_wrap": True},
                    {"header": "Group", "key": "group", "no_wrap": True},
                    {"header": "Reason", "key": "reason", "overflow": "fold"},
                ],
                zsh_unused(host_name, context_name),
                narrow_headers={"Kind", "Name", "Reason"},
            )
            return
        elif getattr(args, "zsh_command", None) == "overrides":
            rows = zsh_overrides(host_name, context_name)
            if not rows:
                console.print("[green]No host-specific overrides found[/green]")
                return
            _render_table(
                f"Zsh Overrides ({host_name}:{context_name})",
                [
                    {"header": "Name", "key": "logical_name", "style": "cyan"},
                    {"header": "Common Target", "key": "common_target", "overflow": "ellipsis"},
                    {"header": "Host Target", "key": "host_target", "overflow": "ellipsis"},
                ],
                rows,
                narrow_headers={"Name", "Host Target"},
            )
            return
        elif getattr(args, "zsh_command", None) == "phases":
            _render_table(
                f"Zsh Phases ({host_name}:{context_name})",
                [
                    {"header": "Phase", "key": "phase", "no_wrap": True},
                    {"header": "Files", "render": lambda row: row["files"], "justify": "right", "no_wrap": True},
                    {"header": "Plugins", "render": lambda row: row["plugins"], "justify": "right", "no_wrap": True},
                    {"header": "Total", "render": lambda row: row["total"], "justify": "right", "no_wrap": True},
                ],
                zsh_phases(host_name, context_name),
                narrow_headers={"Phase", "Total"},
            )
            return
        elif getattr(args, "zsh_command", None) == "why":
            info = zsh_why(host_name, context_name, args.item)
            _render_kv_table(f"Zsh Why ({host_name}:{context_name})", list(info.items()))
            return
        elif getattr(args, "zsh_command", None) == "trace":
            _render_table(
                f"Zsh Trace ({host_name}:{context_name})",
                [
                    {"header": "#", "render": lambda row: row["index"], "justify": "right", "no_wrap": True},
                    {"header": "Phase", "key": "phase", "no_wrap": True},
                    {"header": "Type", "key": "category", "no_wrap": True},
                    {"header": "Name", "key": "logical_name", "style": "cyan"},
                    {"header": "Group", "key": "group", "no_wrap": True},
                ],
                startup_trace(host_name, context_name),
                narrow_headers={"#", "Phase", "Name"},
            )
            return
        elif getattr(args, "zsh_command", None) == "sources":
            sub = getattr(args, "zsh_sources_command", None) or "list"
            if sub == "list":
                _render_table(
                    f"Zsh Sources ({host_name}:{context_name})",
                    [
                        {"header": "Phase", "render": lambda row: row.get("phase_public", row.get("phase", "")), "no_wrap": True},
                        {"header": "Category", "key": "category", "no_wrap": True},
                        {"header": "Name", "key": "logical_name", "style": "cyan"},
                        {"header": "Order", "render": lambda row: row.get("order", ""), "justify": "right", "no_wrap": True},
                    ],
                    source_rows(host_name, context_name),
                    narrow_headers={"Phase", "Name", "Order"},
                )
                return
            if sub == "why":
                info = zsh_why(host_name, context_name, args.item)
                _render_kv_table(f"Zsh Source Why ({host_name}:{context_name})", list(info.items()))
                return
            if sub == "order":
                result = set_source_order(args.item, args.order, scope_host=getattr(args, "scope_host", None))
                console.print(f"[green]Updated source order[/green] {result['logical_name']} -> {result['order']}")
                return
            if sub == "phase":
                result = set_source_phase(args.item, args.phase, scope_host=getattr(args, "scope_host", None))
                console.print(f"[green]Updated source phase[/green] {result['logical_name']} -> {result['phase']}")
                return
            if sub == "move":
                result = move_source(args.item, before=getattr(args, "before", None), after=getattr(args, "after", None), scope_host=getattr(args, "scope_host", None))
                console.print(f"[green]Moved source[/green] {result['logical_name']} -> {result['order']}")
                return
            if sub == "normalize":
                changes = normalize_sources(write_filename_prefixes=getattr(args, "write_filename_prefixes", False))
                console.print(f"[green]Normalized sources[/green] count={len(changes)}")
                return
        elif getattr(args, "zsh_command", None) == "startup":
            sub = getattr(args, "zsh_startup_command", None) or "plan"
            if sub == "plan":
                _render_table(
                    f"Zsh Startup Plan ({host_name}:{context_name})",
                    [
                        {"header": "Phase", "render": lambda row: row.get("phase_public", row.get("phase", "")), "no_wrap": True},
                        {"header": "Type", "key": "category", "no_wrap": True},
                        {"header": "Name", "key": "logical_name", "style": "cyan"},
                        {"header": "Group", "key": "group", "no_wrap": True},
                        {"header": "Order", "render": lambda row: row.get("order", ""), "justify": "right", "no_wrap": True},
                    ],
                    startup_plan(host_name, context_name),
                    narrow_headers={"Phase", "Name", "Order"},
                )
                return
            if sub == "doctor":
                issues = startup_doctor(host_name, context_name)
                if not issues:
                    console.print("[green]startup checks passed[/green]")
                else:
                    for issue in issues:
                        console.print(f"[yellow]{issue}[/yellow]")
                return
            if sub == "trace":
                _render_table(
                    f"Zsh Startup Trace ({host_name}:{context_name})",
                    [
                        {"header": "#", "render": lambda row: row["index"], "justify": "right", "no_wrap": True},
                        {"header": "Phase", "key": "phase", "no_wrap": True},
                        {"header": "Type", "key": "category", "no_wrap": True},
                        {"header": "Name", "key": "logical_name", "style": "cyan"},
                        {"header": "Group", "key": "group", "no_wrap": True},
                    ],
                    startup_trace(host_name, context_name),
                    narrow_headers={"#", "Phase", "Name"},
                )
                return
            if sub == "why":
                info = startup_why(host_name, context_name, args.item)
                _render_kv_table(f"Zsh Startup Why ({host_name}:{context_name})", list(info.items()))
                return
        elif getattr(args, "zsh_command", None) == "mode":
            sub = getattr(args, "zsh_mode_command", None) or "set"
            if sub == "set":
                result = set_mode(args.mode)
                render_zsh(get_host(), dry_run=False)
                console.print(f"[green]Set zsh plugin mode[/green] {result['mode']}")
                return
        elif getattr(args, "zsh_command", None) == "hook":
            sub = getattr(args, "zsh_hook_command", None) or "status"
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
            sub = getattr(args, "zsh_completion_command", None) or "script"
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
                if getattr(args, "context", None):
                    issues = completion_doctor(getattr(args, "host", None) or host_name, getattr(args, "context"))
                else:
                    issues = completion_doctor(getattr(args, "host", None) or host_name)
                if not issues:
                    console.print("[green]zsh completion checks passed[/green]")
                else:
                    for issue in issues:
                        console.print(f"[yellow]{issue}[/yellow]")
                return
        elif getattr(args, "zsh_command", None) == "zinit":
            sub = getattr(args, "zsh_zinit_command", None) or "doctor"
            if sub == "doctor":
                issues = startup_doctor(host_name, context_name)
                if not issues:
                    console.print("[green]zinit checks passed[/green]")
                else:
                    for issue in issues:
                        console.print(f"[yellow]{issue}[/yellow]")
                return
            if sub == "order":
                table = Table(title=f"Zinit Order ({host_name}:{context_name})")
                table.add_column("Phase")
                table.add_column("Group")
                table.add_column("Plugin")
                table.add_column("Active")
                for row in plugin_rows(host_name, context_name):
                    table.add_row(row["phase"], row["group"], str(row["plugin"]), "yes" if row["active_for_host"] else "no")
                console.print(table)
                return
            if sub == "blocks":
                for row in zinit_blocks(host_name, context_name):
                    console.print(f"[cyan]{row['phase']}[/cyan]")
                    console.print(row["content"])
                return
            if sub == "why":
                info = zinit_why(host_name, context_name, args.plugin)
                table = Table(title=f"Zinit Why ({host_name}:{context_name})")
                table.add_column("Field", style="bold")
                table.add_column("Value")
                for key, value in info.items():
                    table.add_row(str(key), str(value))
                console.print(table)
                return
            if sub == "completions":
                table = Table(title=f"Zinit Completion Plugins ({host_name}:{context_name})")
                table.add_column("Group")
                table.add_column("Plugin")
                table.add_column("Phase")
                for row in plugin_rows(host_name, context_name):
                    name = str(row["plugin"])
                    if row["active_for_host"] and ("completion" in row["group"] or "comp" in name or "fzf-tab" in name):
                        table.add_row(row["group"], name, row["phase"])
                console.print(table)
                return
        elif getattr(args, "zsh_command", None) == "plugins":
            sub = getattr(args, "zsh_plugins_command", None) or "list"
            if sub == "list":
                _render_table(
                    "Zsh Plugins",
                    [
                        {"header": "Group", "key": "group", "no_wrap": True},
                        {"header": "Plugin", "render": lambda row: str(row.get("plugin", "")), "style": "cyan"},
                        {"header": "Enabled", "render": lambda row: "on" if row.get("enabled", True) else "off", "no_wrap": True},
                        {"header": "Phase", "key": "phase", "no_wrap": True},
                        {"header": "Order", "render": lambda row: row.get("order", ""), "justify": "right", "no_wrap": True},
                        {"header": "Active", "render": lambda row: "yes" if row.get("active_for_host", False) else "no", "no_wrap": True},
                    ],
                    plugin_rows(host_name, context_name),
                    narrow_headers={"Plugin", "Enabled", "Phase", "Active"},
                )
                return
            elif sub in {"enable", "disable", "toggle"}:
                pattern = getattr(args, "pattern", None)
                if pattern:
                    if sub == "toggle":
                        results = set_plugins_enabled_by_pattern(pattern, toggle=True, group=getattr(args, "group", None), host=host_name)
                    elif sub == "enable":
                        results = set_plugins_enabled_by_pattern(pattern, enabled=True, group=getattr(args, "group", None), host=host_name)
                    else:
                        results = set_plugins_enabled_by_pattern(pattern, enabled=False, group=getattr(args, "group", None), host=host_name)
                    render_zsh(host_name, dry_run=False, context=context_name)
                    console.print(f"[green]Updated plugins[/green] pattern={pattern} count={len(results)}")
                    return
                if sub == "toggle":
                    result = set_plugin_enabled(args.plugin, toggle=True, group=getattr(args, "group", None), host=host_name)
                elif sub == "enable":
                    result = set_plugin_enabled(args.plugin, enabled=True, group=getattr(args, "group", None), host=host_name)
                else:
                    result = set_plugin_enabled(args.plugin, enabled=False, group=getattr(args, "group", None), host=host_name)
                render_zsh(host_name, dry_run=False, context=context_name)
                console.print(f"[green]Updated plugin[/green] {result['plugin']} in group {result['group']}")
                return
            elif sub == "add":
                if getattr(args, "interactive", False) or not getattr(args, "plugin", None):
                    if not getattr(args, "group", None):
                        selected_group = run_fzf([row["group"] for row in group_rows()], "Select target group: ")
                        if selected_group:
                            args.group = selected_group
                    args.plugin = _pick_or_prompt_name(
                        args.plugin,
                        prompt_label="plugin name",
                        input_prompt="Enter plugin name: ",
                    )
                    if not args.plugin:
                        console.print("[yellow]Plugin add cancelled[/yellow]")
                        return
                result = add_plugin(
                    args.plugin,
                    group=args.group,
                    phase=getattr(args, "phase", None),
                    host=host_name,
                    order=getattr(args, "order", None),
                    before=getattr(args, "before", None),
                    after=getattr(args, "after", None),
                )
                render_zsh(host_name, dry_run=False, context=context_name)
                console.print(f"[green]Added plugin[/green] {result['plugin']} in group {result['group']}")
                return
            elif sub == "checklist":
                names = list(getattr(args, "plugins", []) or [])
                if not names:
                    rows = plugin_rows(host_name, context_name)
                    options, mapping = _checklist_options(rows, "plugin")
                    names = [mapping[item] for item in run_fzf_multi(options, "Toggle plugins (TAB to select): ") if item in mapping]
                updated = []
                for name in names:
                    updated.append(set_plugin_enabled(name, toggle=True, host=host_name))
                if updated:
                    render_zsh(host_name, dry_run=False, context=context_name)
                    console.print(f"[green]Toggled plugins[/green] count={len(updated)}")
                else:
                    console.print("[yellow]No plugins selected[/yellow]")
                return
            elif sub == "remove":
                pattern = getattr(args, "pattern", None)
                if pattern:
                    removed = remove_plugins_by_pattern(pattern, group=getattr(args, "group", None))
                    render_zsh(host_name, dry_run=False, context=context_name)
                    console.print(f"[green]Removed plugins[/green] pattern={pattern} count={len(removed)}")
                    return
                result = remove_plugin(args.plugin, group=getattr(args, "group", None))
                render_zsh(host_name, dry_run=False, context=context_name)
                console.print(f"[green]Removed plugin[/green] {result['plugin']} from group {result['group']}")
                return
            elif sub == "move":
                result = move_plugin(
                    args.plugin,
                    destination_group=getattr(args, "destination_group", None),
                    source_group=getattr(args, "group", None),
                    before=getattr(args, "before", None),
                    after=getattr(args, "after", None),
                )
                render_zsh(host_name, dry_run=False, context=context_name)
                console.print(f"[green]Moved plugin[/green] {result['plugin']} from {result['from_group']} to {result['to_group']}")
                return
            elif sub == "order":
                result = set_plugin_order(args.plugin, args.order, group=getattr(args, "group", None))
                render_zsh(host_name, dry_run=False, context=context_name)
                console.print(f"[green]Updated plugin order[/green] {result['plugin']} -> {result['order']}")
                return
            elif sub == "why":
                info = zinit_why(host_name, context_name, args.plugin)
                _render_kv_table(f"Plugin Why ({host_name}:{context_name})", list(info.items()))
                return
            elif sub == "lucid":
                result = set_plugin_lucid(args.plugin, args.state == "on", group=getattr(args, "group", None))
                render_zsh(host_name, dry_run=False, context=context_name)
                console.print(f"[green]Updated plugin lucid flag[/green] {result['plugin']}")
                return
            elif sub == "lazy":
                result = set_plugin_lazy(args.plugin, args.wait, group=getattr(args, "group", None))
                render_zsh(host_name, dry_run=False, context=context_name)
                console.print(f"[green]Updated plugin wait[/green] {result['plugin']} -> {result['wait']}")
                return
            elif sub == "phase":
                result = set_plugin_phase(args.plugin, args.phase, group=getattr(args, "group", None))
                render_zsh(host_name, dry_run=False, context=context_name)
                console.print(f"[green]Updated plugin phase[/green] {result['plugin']} -> {result['phase']}")
                return
        elif getattr(args, "zsh_command", None) == "groups":
            sub = getattr(args, "zsh_groups_command", None) or "list"
            if sub == "list":
                _render_table(
                    "Zsh Plugin Groups",
                    [
                        {"header": "Group", "key": "group", "style": "cyan"},
                        {"header": "Enabled", "render": lambda row: "on" if row.get("enabled", True) else "off", "no_wrap": True},
                        {"header": "Phase", "key": "phase", "no_wrap": True},
                        {"header": "Order", "render": lambda row: row.get("order", ""), "justify": "right", "no_wrap": True},
                        {"header": "Plugins", "render": lambda row: row.get("plugin_count", ""), "justify": "right", "no_wrap": True},
                        {"header": "Active", "render": lambda row: "yes" if row.get("active_for_host", False) else "no", "no_wrap": True},
                    ],
                    group_rows(host_name, context_name),
                    narrow_headers={"Group", "Enabled", "Phase", "Active"},
                )
                return
            elif sub in {"enable", "disable", "toggle"}:
                if sub == "toggle":
                    result = set_group_enabled(args.group, toggle=True, host=host_name)
                elif sub == "enable":
                    result = set_group_enabled(args.group, enabled=True, host=host_name)
                else:
                    result = set_group_enabled(args.group, enabled=False, host=host_name)
                render_zsh(host_name, dry_run=False, context=context_name)
                console.print(f"[green]Updated group[/green] {result['group']}")
                return
            elif sub == "add":
                args.group = _pick_or_prompt_name(
                    args.group,
                    prompt_label="group name",
                    input_prompt="Enter new group name: ",
                )
                if not args.group:
                    console.print("[yellow]Group add cancelled[/yellow]")
                    return
                result = add_group(args.group, phase=getattr(args, "phase", None), description=getattr(args, "description", None), order=getattr(args, "order", None))
                render_zsh(host_name, dry_run=False, context=context_name)
                console.print(f"[green]Added group[/green] {result['group']}")
                return
            elif sub == "checklist":
                names = list(getattr(args, "groups", []) or [])
                if not names:
                    rows = group_rows(host_name, context_name)
                    options, mapping = _checklist_options(rows, "group")
                    names = [mapping[item] for item in run_fzf_multi(options, "Toggle groups (TAB to select): ") if item in mapping]
                updated = []
                for name in names:
                    updated.append(set_group_enabled(name, toggle=True, host=host_name))
                if updated:
                    render_zsh(host_name, dry_run=False, context=context_name)
                    console.print(f"[green]Toggled groups[/green] count={len(updated)}")
                else:
                    console.print("[yellow]No groups selected[/yellow]")
                return
            elif sub == "remove":
                result = remove_group(args.group)
                render_zsh(host_name, dry_run=False, context=context_name)
                console.print(f"[green]Removed group[/green] {result['group']}")
                return
            elif sub == "rename":
                result = rename_group(args.group, args.new_name)
                render_zsh(host_name, dry_run=False, context=context_name)
                console.print(f"[green]Renamed group[/green] {result['group']} -> {result['new_group']}")
                return
            elif sub == "order":
                result = set_group_order(args.group, args.order)
                render_zsh(host_name, dry_run=False, context=context_name)
                console.print(f"[green]Updated group order[/green] {result['group']} -> {result['order']}")
                return
            elif sub == "why":
                info = group_why(host_name, context_name, args.group)
                _render_kv_table(f"Group Why ({host_name}:{context_name})", list(info.items()))
                return

        zsh_parser.print_help()
        return


    elif args.command == "prune":
        prune_backups(verbose=getattr(args, 'verbose', False), quiet=getattr(args, 'quiet', False))
        return

    elif args.command == "bin":
        runtime = _resolve_cli_runtime(getattr(args, "host", None), None)
        host_name = runtime["host"]
        sub = getattr(args, "bin_command", None) or "list"
        if sub == "list":
            rows = binary_rows(
                scope=getattr(args, "scope", None),
                host=host_name,
                unmanaged=getattr(args, "unmanaged", False),
                include_completion_assets=getattr(args, "include_completion_assets", False),
                include_git_status=getattr(args, "detailed", False),
            )
            columns = [
                {"header": "Name", "key": "name", "style": "cyan"},
                {"header": "Scope", "key": "scope", "no_wrap": True},
                {"header": "Host", "key": "host", "no_wrap": True},
                {"header": "Enabled", "render": lambda row: "on" if row.get("enabled", True) else "off", "no_wrap": True},
            ]
            narrow_headers = {"Name", "Enabled"}
            if getattr(args, "detailed", False):
                columns.extend(
                    [
                        {"header": "Type", "key": "asset_kind", "no_wrap": True},
                        {"header": "Path", "render": lambda row: str(row.get("path") or ""), "overflow": "ellipsis"},
                        {"header": "Exec", "render": lambda row: "yes" if row.get("executable", False) else "no", "no_wrap": True},
                        {"header": "Language", "key": "language", "no_wrap": True},
                        {"header": "Interpreter", "key": "interpreter", "overflow": "ellipsis"},
                        {"header": "Completion", "key": "completion_status", "no_wrap": True},
                        {"header": "Completion Path", "render": lambda row: str(row.get("completion_path") or ""), "overflow": "ellipsis"},
                        {"header": "Backup", "render": lambda row: "yes" if row.get("backup_local") else "no", "no_wrap": True},
                        {"header": "Git", "key": "git_status", "overflow": "ellipsis"},
                    ]
                )
                narrow_headers = {"Name", "Enabled", "Type", "Language", "Completion"}
            else:
                columns.extend(
                    [
                        {"header": "Language", "key": "language", "no_wrap": True},
                        {"header": "Completion", "key": "completion_status", "no_wrap": True},
                    ]
                )
                narrow_headers = {"Name", "Enabled", "Language", "Completion"}
            _render_table("Managed Binaries", columns, rows, narrow_headers=narrow_headers)
            return
        if sub == "show":
            args.name = _pick_or_prompt_name(args.name, prompt_label="binary", options=binary_names(), input_prompt="Enter binary name: ")
            if not args.name:
                console.print("[yellow]No binary selected[/yellow]")
                return
            info = _guarded(show_binary, args.name)
            row = info["row"]
            items = [(key, row.get(key, "")) for key in ("name", "scope", "host", "target_name", "description", "kind", "interpreter", "completion_status", "backup_local", "backup_git_safety_ref", "git_status")]
            items.extend(
                [
                    ("asset_kind", row.get("asset_kind", "")),
                    ("language", row.get("language", "")),
                    ("aliases", ", ".join(row.get("aliases", []))),
                    ("path", row.get("path") or ""),
                    ("completion_path", row.get("completion_path") or ""),
                ]
            )
            _render_kv_table(f"Binary: {args.name}", items)
            return
        if sub == "add":
            args.name = _pick_or_prompt_name(args.name, prompt_label="binary name", input_prompt="Enter binary name: ")
            if not args.name:
                console.print("[yellow]Binary add cancelled[/yellow]")
                return
            if not getattr(args, "interpreter", None):
                selected = run_fzf(["<none>", *DEFAULT_INTERPRETERS], "Select interpreter: ")
                if selected and selected != "<none>":
                    args.interpreter = selected
            result = _guarded(
                add_binary,
                args.name,
                scope=args.scope,
                host=host_name if args.scope == "host" else getattr(args, "host", None),
                description=getattr(args, "description", ""),
                kind=getattr(args, "kind", "script"),
                interpreter=getattr(args, "interpreter", "") or "",
                with_completion=getattr(args, "with_completion", False),
                completion_kind=getattr(args, "completion_kind", "zsh"),
                generated_by=getattr(args, "generated_by", "") or "",
                tags=list(getattr(args, "tags", []) or []),
            )
            _open_in_editor(result["path"])
            if result.get("completion_path"):
                _open_in_editor(result["completion_path"])
            console.print(f"[green]Added binary[/green] {result['name']} -> {result['path']}")
            return
        if sub == "import":
            result = import_binary(Path(args.path), name=getattr(args, "name", None), description=getattr(args, "description", ""), tags=list(getattr(args, "tags", []) or []))
            console.print(f"[green]Imported binary[/green] {result['name']} -> {result['path']}")
            return
        if sub == "edit":
            args.name = _pick_or_prompt_name(args.name, prompt_label="binary", options=binary_names(), input_prompt="Enter binary name: ")
            if not args.name:
                console.print("[yellow]No binary selected[/yellow]")
                return
            for path in _guarded(edit_binary_targets, args.name, completion=getattr(args, "completion", False)):
                _open_in_editor(path)
            return
        if sub == "remove":
            args.name = _pick_or_prompt_name(args.name, prompt_label="binary", options=binary_names(), input_prompt="Enter binary name: ")
            if not args.name:
                console.print("[yellow]No binary selected[/yellow]")
                return
            result = _guarded(remove_binary, args.name)
            console.print(f"[green]Removed binary[/green] {result['name']}")
            if result.get("git_safety_ref"):
                console.print(f"[cyan]Git safety ref[/cyan] {result['git_safety_ref']}")
            return
        if sub == "move":
            args.name = _pick_or_prompt_name(args.name, prompt_label="binary", options=binary_names(), input_prompt="Enter binary name: ")
            if not args.name:
                console.print("[yellow]No binary selected[/yellow]")
                return
            if not getattr(args, "to", None):
                args.to = run_fzf(["common", "host"], "Move binary to scope: ")
            if not args.to:
                console.print("[yellow]Binary move cancelled[/yellow]")
                return
            result = _guarded(move_binary, args.name, scope=args.to, host=host_name if args.to == "host" else getattr(args, "host", None))
            console.print(f"[green]Moved binary[/green] {result['name']} -> {result['scope']} {result['host']}")
            return
        if sub == "rename":
            args.name = _pick_or_prompt_name(args.name, prompt_label="binary", options=binary_names(), input_prompt="Enter binary name: ")
            if not args.name:
                console.print("[yellow]No binary selected[/yellow]")
                return
            if not getattr(args, "new_name", None):
                args.new_name = input("Enter new binary name: ").strip()
            if not args.new_name:
                console.print("[yellow]Binary rename cancelled[/yellow]")
                return
            result = _guarded(rename_binary, args.name, args.new_name)
            console.print(f"[green]Renamed binary[/green] {result['name']} -> {result['new_name']}")
            return
        if sub in {"enable", "disable", "toggle"}:
            args.name = _pick_or_prompt_name(args.name, prompt_label="binary", options=binary_names(), input_prompt="Enter binary name: ")
            if not args.name:
                console.print("[yellow]No binary selected[/yellow]")
                return
            if sub == "toggle":
                result = _guarded(set_binary_enabled, args.name, toggle=True)
            elif sub == "enable":
                result = _guarded(set_binary_enabled, args.name, enabled=True)
            else:
                result = _guarded(set_binary_enabled, args.name, enabled=False)
            console.print(f"[green]Updated binary[/green] {result['name']} enabled={result['enabled']}")
            return
        if sub == "backup":
            args.name = _pick_or_prompt_name(args.name, prompt_label="binary", options=binary_names(), input_prompt="Enter binary name: ")
            if not args.name:
                console.print("[yellow]No binary selected[/yellow]")
                return
            result = _guarded(backup_binary, args.name, include_git_safety=False)
            console.print(f"[green]Backed up binary[/green] {result['name']} -> {result['backup_path']}")
            if result.get("git_safety_ref"):
                console.print(f"[cyan]Git safety ref[/cyan] {result['git_safety_ref']}")
            return
        if sub == "restore":
            args.name = _pick_or_prompt_name(args.name, prompt_label="binary", options=binary_names(), input_prompt="Enter binary name: ")
            if not args.name:
                console.print("[yellow]No binary selected[/yellow]")
                return
            result = _guarded(restore_binary, args.name)
            console.print(f"[green]Restored binary[/green] {result['name']} from {result['backup_path']}")
            return
        if sub == "doctor":
            issues = binary_doctor(getattr(args, "name", None))
            _render_table(
                "Binary Doctor",
                [
                    {"header": "Name", "key": "name", "style": "cyan"},
                    {"header": "Type", "key": "asset_kind", "no_wrap": True},
                    {"header": "Scope", "key": "scope", "no_wrap": True},
                    {"header": "Host", "key": "host", "no_wrap": True},
                    {"header": "Problems", "render": lambda row: ", ".join(row["problems"]) or "ok", "overflow": "fold"},
                ],
                issues,
                narrow_headers={"Name", "Type", "Problems"},
            )
            return
        if sub == "inventory":
            rows = inventory_rows(kind="all", scope=getattr(args, "scope", None), host=host_name)
            _render_table(
                "Binary Inventory",
                [
                    {"header": "Kind", "key": "kind", "no_wrap": True},
                    {"header": "Name", "key": "name", "style": "cyan"},
                    {"header": "Scope", "key": "scope", "no_wrap": True},
                    {"header": "Host", "key": "host", "no_wrap": True},
                    {"header": "Path", "render": lambda row: str(row["path"] or ""), "overflow": "ellipsis"},
                ],
                rows,
                narrow_headers={"Kind", "Name"},
            )
            return
        if sub == "orphaned":
            rows = completion_inventory(scope=getattr(args, "scope", None), host=host_name)
            _render_table(
                "Orphaned Completions",
                [
                    {"header": "Name", "key": "name", "style": "cyan"},
                    {"header": "Scope", "key": "scope", "no_wrap": True},
                    {"header": "Host", "key": "host", "no_wrap": True},
                    {"header": "Path", "render": lambda row: str(row["path"]), "overflow": "ellipsis"},
                ],
                rows,
                narrow_headers={"Name", "Scope"},
            )
            return
        if sub == "checklist":
            names = list(getattr(args, "names", []) or [])
            if not names:
                rows = binary_rows(host=host_name, include_completion_assets=getattr(args, "include_completion_assets", False))
                options = []
                mapping = {}
                for row in rows:
                    state = "on" if row["enabled"] else "off"
                    scope_label = row["scope"] if not row["host"] else f"{row['scope']}:{row['host']}"
                    label = f"[{state}] {row['name']} ({scope_label}, completion={row['completion_status']})"
                    options.append(label)
                    mapping[label] = row["name"]
                selected = run_fzf_multi(options, "Toggle binaries (TAB to select): ")
                names = [mapping[item] for item in selected if item in mapping]
            updated = [set_binary_enabled(name, toggle=True) for name in names]
            console.print(f"[green]Toggled binaries[/green] count={len(updated)}")
            return
        if sub == "shadow-map":
            rows = inventory_rows(kind="shadow-map")
            _render_table(
                "Binary Shadow Map",
                [
                    {"header": "Command", "key": "name", "style": "cyan"},
                    {"header": "Providers", "render": lambda row: ", ".join(row.get("providers", [])), "overflow": "fold"},
                ],
                rows,
                narrow_headers={"Command", "Providers"},
            )
            return
        bin_parser.print_help()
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

        elif getattr(args, 'git_command', None) == "status":
            # Handle git status subcommand
            git_status_main(args)

        elif getattr(args, 'git_command', None) == "resolve":
            # Handle git resolve subcommand
            resolve_conflicts_main(args)
        else:
            git_parser.print_help()
    else:
        parser.print_help()


def main() -> int | None:
    try:
        return _main_impl()
    except KeyboardInterrupt:
        console.print("[yellow]Cancelled.[/yellow]")
        return 130
    except EOFError:
        console.print("[yellow]Input cancelled.[/yellow]")
        return 130


if __name__ == "__main__":
    raise SystemExit(main() or 0)
