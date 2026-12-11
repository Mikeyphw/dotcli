"""CLI interaction helpers for prompts, editors, and legacy-safe tables."""

from __future__ import annotations

import argparse
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from rich import box
from rich.console import Console
from rich.table import Table
from rich.theme import Theme

from dotcli.cancellation import run_cancellable
from dotcli.cli.presenters import print_error, print_success
from dotcli.cli.runtime import stdout_console
from dotcli.config_validation import validate_dotclirc_config
from dotcli.dotclirc_manager import dotclirc_dir, load_dotclirc
from dotcli.errors import translate_legacy_error
from dotcli.execution_progress import declare_plan, execute_unit
from dotcli.invariants import canonical_host_kind
from dotcli.paths import config_file, legacy_config_files
from dotcli.results import OperationResult
from dotcli.services.hosts import metadata_from_values, plan_host_scaffold
from dotcli.shell_assets import shell_asset_editor_state, update_shell_asset_content
from dotcli.zsh import resolve_runtime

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


def interaction_allowed() -> bool:
    """Return whether prompt/fzf/editor flows may take over the terminal."""
    forced = os.environ.get("DOTCLI_NONINTERACTIVE", "").strip().lower()
    if forced in {"1", "true", "yes", "on"}:
        return False
    forced_interactive = os.environ.get("DOTCLI_FORCE_INTERACTIVE", "").strip().lower()
    if forced_interactive in {"1", "true", "yes", "on"}:
        return True
    return bool(sys.stdin.isatty() and sys.stdout.isatty())


def is_narrow_terminal() -> bool:
    return console.width <= NARROW_TABLE_WIDTH


def table_overflow(default: object, narrow: bool) -> object:
    override = os.environ.get("DOTCLI_TABLE_OVERFLOW")
    if override in {"crop", "ellipsis", "fold", "ignore"}:
        return override
    if narrow and default == "ellipsis":
        return "fold"
    return default


def make_table(
    title: str,
    columns: list[dict[str, object]],
    *,
    narrow_headers: set[str] | None = None,
) -> tuple[Table, list[dict[str, object]]]:
    narrow = is_narrow_terminal()
    active = (
        columns
        if not (narrow and narrow_headers)
        else [c for c in columns if str(c["header"]) in narrow_headers]
    )
    table = Table(
        title=title,
        expand=False,
        pad_edge=not narrow,
        box=box.SIMPLE if narrow else box.ROUNDED,
        show_edge=not narrow,
    )
    for column in active:
        header = str(column["header"])
        kwargs = {
            key: value
            for key, value in column.items()
            if key not in {"header", "key", "render"}
        }
        kwargs["overflow"] = table_overflow(kwargs.get("overflow", "ellipsis"), narrow)
        table.add_column(header, **kwargs)
    return table, active


def render_table(
    title: str,
    columns: list[dict[str, object]],
    rows: list[object],
    *,
    narrow_headers: set[str] | None = None,
) -> None:
    table, active = make_table(title, columns, narrow_headers=narrow_headers)
    for row in rows:
        rendered = []
        for column in active:
            value = (
                column["render"](row)
                if callable(column.get("render"))
                else (
                    row.get(str(column.get("key", "")), "")
                    if isinstance(row, dict)
                    else ""
                )
            )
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
    translated = translate_legacy_error(exc)
    raise translated


def print_warning(message: str) -> None:
    console.print(f"[yellow]{message}[/yellow]")


def guarded(callable_obj, *args, **kwargs):
    try:
        return callable_obj(*args, **kwargs)
    except SystemExit:
        raise
    except (ValueError, RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        friendly_error(exc)


def prune_backups(
    dotfiles_dir: Path, *, verbose: bool = False, quiet: bool = False
) -> OperationResult:
    matches = []
    for root, _, files in os.walk(dotfiles_dir):
        for name in files:
            if name.endswith(".bak"):
                matches.append(Path(root) / name)
    removed: list[str] = []
    failures: list[str] = []
    if matches:
        declare_plan(("local", len(matches)))

    def remove(path):
        try:
            path.unlink()
        except OSError as exc:
            failures.append(f"{path}: {exc}")
            if not quiet:
                print_error(console, exc)
            return False
        removed.append(str(path))
        if verbose and not quiet:
            print_success(console, f"Removed {path}")
        return True

    for path in matches:
        execute_unit("local", lambda path=path: remove(path))
    if not quiet:
        console.print(f"Removed {len(removed)} backup file(s).")
        if failures:
            console.print(
                f"[red]Failed to remove {len(failures)} backup file(s).[/red]"
            )
    if failures:
        return OperationResult.failure(
            "Backup prune completed with failures",
            successes=removed,
            failures=failures,
        )
    return OperationResult.success(
        "Backup prune completed",
        successes=removed,
    )


def resolve_cli_runtime(
    host: str | None = None, context: str | None = None
) -> dict[str, str]:
    return resolve_runtime(host, context)


def load_dotclirc_manifest() -> tuple[Path, dict[str, Any]]:
    path = Path(config_file())
    data = load_dotclirc(path, legacy_config_files())
    validate_dotclirc_config(data, dotclirc_dir(path))
    return path, dict(data)


def default_dotclirc_host_files(
    host: str, metadata: dict[str, Any] | None = None
) -> dict[str, dict[str, Any]]:
    host_kind = canonical_host_kind(host, metadata)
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
    if host_kind == "termux":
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
    if host_kind != "termux":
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
    default_files = default_dotclirc_host_files(host, host_entry)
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


def write_host_scaffold(
    host: str, *, force: bool = False, dry_run: bool = False
) -> dict[str, list[Path]]:
    return plan_host_scaffold(host, force=force, dry_run=dry_run)


def print_host_scaffold(
    console_obj: Console, result: dict[str, list[Path]], *, dry_run: bool = False
) -> None:
    label = "Planned" if dry_run else "Created"
    for group in ("dirs", "files"):
        for path in result.get(group, []):
            console_obj.print(f"{label} {group[:-1]}: {path}")


def open_in_editor(path: Path) -> None:
    if not interaction_allowed():
        raise ValueError("interactive editor is disabled in noninteractive mode")
    editor = os.environ.get("EDITOR", "").strip()
    if not editor:
        raise ValueError("$EDITOR is not set")
    command = shlex.split(editor)
    if not command:
        raise ValueError("$EDITOR is invalid")
    run_cancellable([*command, str(path)], check=True, interactive=True)


def edit_text_buffer(initial: str, *, suffix: str = ".txt") -> str:
    with tempfile.NamedTemporaryFile(
        "w+", encoding="utf-8", suffix=suffix, delete=False
    ) as handle:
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
    if state.get("is_secret"):
        import getpass
        import sys

        if (
            not interaction_allowed()
            or not sys.stdin.isatty()
            or not sys.stderr.isatty()
        ):
            raise ValueError(
                "Secret replacement requires a private interactive prompt."
            )
        updated = getpass.getpass("New secret value: ")
        if updated != getpass.getpass("Confirm secret value: "):
            raise ValueError("Secret value confirmation differs.")
    else:
        updated = edit_text_buffer(
            str(state["content"]), suffix=str(state["suffix"])
        ).rstrip("\n")
    result = update_shell_asset_content(kind, key_or_name, updated)
    return {"name": result["name"], "key": result["key"]}


def run_fzf(options: list[str], prompt: str = "Select an option:") -> str | None:
    if not options or not interaction_allowed():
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
        result = run_cancellable(
            cmd,
            mutating=False,
            interactive=True,
            input="\n".join(options),
            text=True,
            capture_output=True,
            check=True,
        )
        selection = result.stdout.strip()
        return selection or None
    except (subprocess.CalledProcessError, FileNotFoundError, PermissionError):
        return None


def run_fzf_multi(
    options: list[str], prompt: str = "Select options (TAB to toggle):"
) -> list[str]:
    if not options or not interaction_allowed():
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
        result = run_cancellable(
            cmd,
            mutating=False,
            interactive=True,
            input="\n".join(options),
            text=True,
            capture_output=True,
            check=True,
        )
        return result.stdout.strip().split("\n") if result.stdout.strip() else []
    except (subprocess.CalledProcessError, FileNotFoundError, PermissionError):
        return []


def checklist_options(
    rows: list[dict[str, Any]], key: str
) -> tuple[list[str], dict[str, str]]:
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
    if input_prompt and interaction_allowed():
        try:
            entered = input(input_prompt).strip()
        except OSError:
            return None
        if entered:
            return entered
    return None
