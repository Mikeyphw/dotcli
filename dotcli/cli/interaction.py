"""CLI interaction helpers for prompts, editors, and legacy-safe tables."""

from __future__ import annotations

import argparse
import os
import shlex
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from rich import box
from rich.console import Console
from rich.table import Table
from rich.theme import Theme

from dotcli.builder import get_hosts
from dotcli.cli.presenters import print_error, print_success
from dotcli.cli.runtime import stdout_console
from dotcli.config_validation import validate_dotclirc_config
from dotcli.dotclirc_manager import dotclirc_dir, load_dotclirc
from dotcli.paths import DOTFILES_DIR, config_file, legacy_config_files
from dotcli.services.hosts import metadata_from_values, plan_host_scaffold
from dotcli.shell_assets import shell_asset_editor_state, update_shell_asset_content
from dotcli.zsh import completion_candidates, resolve_runtime

DRACULA_BG = "#282a36"
DRACULA_FG = "#f8f8f2"
DRACULA_BG_HIGHLIGHT = "#44475a"
DRACULA_INFO = "#6272a4"
DRACULA_BORDER = "#6272a4"
DRACULA_PROMPT = "#50fa7b"
DRACULA_POINTER = "#ff79c6"
DRACULA_MARKER = "#ff5555"
DRACULA_SPINNER = "#ffb86c"
DRACULA_HEADER = "#bd93f9"
DRACULA_FG_HIGHLIGHT = "#8be9fd"

dracula_theme = Theme(
    {
        "red": "#ff5555",
        "yellow": "#ffb86c",
        "green": "#50fa7b",
        "blue": "#8be9fd",
        "cyan": "#6272a4",
        "magenta": "#bd93f9",
        "white": "#f8f8f2",
    }
)
console = stdout_console(theme=dracula_theme)
NARROW_TABLE_WIDTH = 100
TERMUX_HOSTS = {"termux", "termux_root"}


def is_narrow_terminal() -> bool:
    return console.width <= NARROW_TABLE_WIDTH


def table_overflow(default: object, narrow: bool) -> object:
    override = os.environ.get("DOTCLI_TABLE_OVERFLOW")
    if override in {"crop", "ellipsis", "fold", "ignore"}:
        return override
    if narrow and default == "ellipsis":
        return "fold"
    return default


def make_table(title: str, columns: list[dict[str, object]], *, narrow_headers: set[str] | None = None) -> tuple[Table, list[dict[str, object]]]:
    narrow = is_narrow_terminal()
    active = columns if not (narrow and narrow_headers) else [c for c in columns if str(c["header"]) in narrow_headers]
    table = Table(title=title, expand=False, pad_edge=not narrow, box=box.SIMPLE if narrow else box.ROUNDED, show_edge=not narrow)
    for column in active:
        header = str(column["header"])
        kwargs = {key: value for key, value in column.items() if key not in {"header", "key", "render"}}
        kwargs["overflow"] = table_overflow(kwargs.get("overflow", "ellipsis"), narrow)
        table.add_column(header, **kwargs)
    return table, active


def render_table(title: str, columns: list[dict[str, object]], rows: list[object], *, narrow_headers: set[str] | None = None) -> None:
    table, active = make_table(title, columns, narrow_headers=narrow_headers)
    for row in rows:
        rendered = []
        for column in active:
            value = column["render"](row) if callable(column.get("render")) else (row.get(str(column.get("key", "")), "") if isinstance(row, dict) else "")
            rendered.append(str(value))
        table.add_row(*rendered)
    console.print(table)


def render_kv_table(title: str, items: list[tuple[str, object]]) -> None:
    table, _ = make_table(
        title,
        [
            {"header": "Field", "style": "bold", "no_wrap": True, "max_width": 18},
            {"header": "Value", "overflow": "fold"},
        ],
        narrow_headers={"Field", "Value"},
    )
    for key, value in items:
        table.add_row(str(key), str(value))
    console.print(table)


def friendly_error(exc: Exception) -> None:
    print_error(console, exc)
    raise SystemExit(1)


def print_warning(message: str) -> None:
    console.print(f"[yellow]{message}[/yellow]")


def guarded(callable_obj, *args, **kwargs):
    try:
        return callable_obj(*args, **kwargs)
    except SystemExit:
        raise
    except (ValueError, RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        friendly_error(exc)


def prune_backups(dotfiles_dir: Path, *, verbose: bool = False, quiet: bool = False) -> int:
    matches = []
    for root, _, files in os.walk(dotfiles_dir):
        for name in files:
            if name.endswith(".bak"):
                matches.append(Path(root) / name)
    removed = 0
    for path in matches:
        try:
            path.unlink()
            removed += 1
            if verbose and not quiet:
                print_success(console, f"Removed {path}")
        except OSError as exc:
            if not quiet:
                print_error(console, exc)
    if not quiet:
        console.print(f"Removed {removed} backup file(s).")
    return removed


def resolve_cli_runtime(host: str | None = None, context: str | None = None) -> dict[str, str]:
    return resolve_runtime(host, context)


def load_dotclirc_manifest() -> tuple[Path, dict[str, Any]]:
    path = Path(config_file())
    data = load_dotclirc(path, legacy_config_files())
    validate_dotclirc_config(data, dotclirc_dir(path))
    return path, dict(data)


def default_dotclirc_host_files(host: str) -> dict[str, dict[str, Any]]:
    files: dict[str, dict[str, Any]] = {
        "home_sourcing/functions.sh": {
            "target": ".functions",
            "type": "file",
            "category": "home_sourcing",
            "sourced": True,
            "order": 90,
        },
        "home_sourcing/autostart.sh": {
            "target": ".autostart",
            "type": "file",
            "category": "home_sourcing",
            "sourced": True,
            "order": 110,
        },
        "home_sourcing/aliases.sh": {
            "target": ".aliases",
            "type": "file",
            "category": "home_sourcing",
            "sourced": True,
            "order": 120,
        },
        "home_sourcing/exports.sh": {
            "target": ".exports",
            "type": "file",
            "category": "home_sourcing",
            "sourced": True,
            "order": 100,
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
    if host in TERMUX_HOSTS:
        files["sourcing/15-termux-shell.zsh"] = {
            "target": f".config/dotcli/hosts/{host}/15-termux-shell.zsh",
            "type": "file",
            "category": "sourcing",
            "sourced": True,
            "phase": "pre_zinit",
            "order": 30,
        }
        files["tasker"] = {
            "target": None,
            "type": "dir",
        }
    if host not in TERMUX_HOSTS | {"chroot_env", "manjaro_chroot"}:
        files["sourcing/20-host-shell.zsh"] = {
            "target": f".config/dotcli/hosts/{host}/20-host-shell.zsh",
            "type": "file",
            "category": "sourcing",
            "sourced": True,
        }
    return files


def ensure_dotclirc_host_block(config: dict[str, Any], host: str) -> None:
    hosts = config.setdefault("hosts", {})
    host_entry = hosts.setdefault(host, {})
    existing_files = host_entry.get("files", {})
    if not isinstance(existing_files, dict):
        existing_files = {}
    files: dict[str, Any] = {}
    default_files = default_dotclirc_host_files(host)
    for rel_path, default_entry in default_files.items():
        existing_entry = existing_files.get(rel_path)
        if isinstance(existing_entry, dict):
            merged_entry = dict(existing_entry)
            merged_entry.update(default_entry)
            files[rel_path] = merged_entry
        else:
            files[rel_path] = dict(default_entry)
    for rel_path, entry in existing_files.items():
        if rel_path not in files:
            files[rel_path] = dict(entry) if isinstance(entry, dict) else entry
    host_entry["files"] = files


def host_metadata_from_args(args: argparse.Namespace) -> dict[str, Any]:
    return metadata_from_values(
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
    )


def write_host_scaffold(host: str, *, force: bool = False, dry_run: bool = False) -> dict[str, list[Path]]:
    return plan_host_scaffold(host, force=force, dry_run=dry_run)


def print_host_scaffold(console_obj: Console, result: dict[str, list[Path]], *, dry_run: bool = False) -> None:
    label = "Planned" if dry_run else "Created"
    for group in ("dirs", "files"):
        for path in result.get(group, []):
            console_obj.print(f"{label} {group[:-1]}: {path}")


def open_in_editor(path: Path) -> None:
    editor = os.environ.get("EDITOR", "").strip()
    if not editor:
        raise ValueError("$EDITOR is not set")
    command = shlex.split(editor)
    if not command:
        raise ValueError("$EDITOR is invalid")
    subprocess.run([*command, str(path)], check=True)


def edit_text_buffer(initial: str, *, suffix: str = ".txt") -> str:
    with tempfile.NamedTemporaryFile("w+", encoding="utf-8", suffix=suffix, delete=False) as handle:
        handle.write(initial)
        handle.flush()
        temp_path = Path(handle.name)
    try:
        open_in_editor(temp_path)
        return temp_path.read_text(encoding="utf-8")
    finally:
        temp_path.unlink(missing_ok=True)


def edit_shell_asset_entry(kind: str, key_or_name: str) -> dict[str, str]:
    state = shell_asset_editor_state(kind, key_or_name)
    updated = edit_text_buffer(str(state["content"]), suffix=str(state["suffix"]))
    result = update_shell_asset_content(kind, key_or_name, updated.rstrip("\n"))
    return {"name": result["name"], "key": result["key"]}


def run_fzf(options: list[str], prompt: str = "Select an option:") -> str | None:
    if not options:
        return None
    cmd = [
        "fzf",
        "--prompt",
        prompt,
        "--color",
        (
            f"bg:{DRACULA_BG},fg:{DRACULA_FG},bg+:{DRACULA_BG_HIGHLIGHT},"
            f"fg+:{DRACULA_FG_HIGHLIGHT},info:{DRACULA_INFO},border:{DRACULA_BORDER},"
            f"prompt:{DRACULA_PROMPT},pointer:{DRACULA_POINTER},marker:{DRACULA_MARKER},"
            f"spinner:{DRACULA_SPINNER},header:{DRACULA_HEADER}"
        ),
    ]
    try:
        result = subprocess.run(
            cmd,
            input="\n".join(options),
            text=True,
            capture_output=True,
            check=True,
        )
        selection = result.stdout.strip()
        return selection or None
    except (subprocess.CalledProcessError, FileNotFoundError, PermissionError):
        return None


def run_fzf_multi(options: list[str], prompt: str = "Select options (TAB to toggle):") -> list[str]:
    if not options:
        return []
    cmd = [
        "fzf",
        "--multi",
        "--prompt",
        prompt,
        "--color",
        (
            f"bg:{DRACULA_BG},fg:{DRACULA_FG},bg+:{DRACULA_BG_HIGHLIGHT},"
            f"fg+:{DRACULA_FG_HIGHLIGHT},info:{DRACULA_INFO},border:{DRACULA_BORDER},"
            f"prompt:{DRACULA_PROMPT},pointer:{DRACULA_POINTER},marker:{DRACULA_MARKER},"
            f"spinner:{DRACULA_SPINNER},header:{DRACULA_HEADER}"
        ),
    ]
    try:
        result = subprocess.run(
            cmd,
            input="\n".join(options),
            text=True,
            capture_output=True,
            check=True,
        )
        return result.stdout.strip().split("\n") if result.stdout.strip() else []
    except (subprocess.CalledProcessError, FileNotFoundError, PermissionError):
        return []


def checklist_options(rows: list[dict[str, Any]], key: str) -> tuple[list[str], dict[str, str]]:
    options: list[str] = []
    mapping: dict[str, str] = {}
    for row in rows:
        name = str(row.get(key, ""))
        state = "on" if row.get("enabled", True) else "off"
        active = "active" if row.get("active_for_host", False) else "inactive"
        label = f"[{state}] {name} ({active})"
        options.append(label)
        mapping[label] = name
    return options, mapping


def pick_or_prompt_name(
    value: str | None,
    *,
    prompt_label: str,
    options: list[str] | None = None,
    input_prompt: str | None = None,
) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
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


def prompt_host_selection(*, include_all: bool = True) -> list[str]:
    hosts = get_hosts()
    if not hosts:
        print_warning("No hosts available.")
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


def prompt_context_selection() -> list[str]:
    contexts = completion_candidates("runtime_contexts")
    if not contexts:
        return []
    options = ["Default Context"] + contexts
    selected = run_fzf(options, "Select shell context: ")
    if not selected or selected == "Default Context":
        return []
    return ["-C", selected]


def interactive_menu() -> list[str]:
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
            args.extend(prompt_host_selection(include_all=True))
            flag_map = {
                "Verbose Output": "-v",
                "Quiet Mode": "-q",
                "Dry Run (no changes)": "--dry-run",
                "Force Refresh": "--refresh",
                "Regenerate compatibility files for all hosts": "--all-hosts",
                "Delete Existing Generated Shell Files": "--delete-generated",
            }
        else:
            args.extend(prompt_host_selection(include_all=False))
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

    return args
