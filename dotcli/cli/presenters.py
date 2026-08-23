"""CLI presenters for tables, status output, and user-facing errors."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping, Any, Iterable

from rich.console import Console
from rich.table import Table

from dotcli.errors import DotcliError


def create_stdout_console(*, theme=None) -> Console:
    return Console(theme=theme)


def create_stderr_console(*, theme=None) -> Console:
    return Console(stderr=True, theme=theme)


def print_cancelled(console: Console, message: str = "Cancelled.") -> None:
    console.print(f"[yellow]{message}[/yellow]")


def print_error(console: Console, error: Exception) -> None:
    if isinstance(error, DotcliError):
        console.print(f"[red]{error}[/red]")
    else:
        console.print(f"[red]{type(error).__name__}: {error}[/red]")


def print_success(console: Console, message: str) -> None:
    console.print(f"[green]{message}[/green]")


def render_key_value_table(
    console: Console, title: str, items: Iterable[tuple[str, object]]
) -> None:
    table = Table(title=title)
    table.add_column("Field", style="bold")
    table.add_column("Value")
    for key, value in items:
        table.add_row(str(key), str(value))
    console.print(table)


def render_data_table(
    console: Console,
    title: str,
    columns: list[dict[str, Any]],
    rows: Iterable[Mapping[str, Any]],
) -> None:
    table = Table(title=title)
    for column in columns:
        kwargs = {
            k: v for k, v in column.items() if k not in {"header", "key", "render"}
        }
        table.add_column(column["header"], **kwargs)
    for row in rows:
        values: list[str] = []
        for column in columns:
            if "render" in column:
                value = column["render"](row)
            else:
                value = row.get(column.get("key", ""), "")
            values.append("" if value is None else str(value))
        table.add_row(*values)
    console.print(table)


def render_host_scaffold_result(
    console: Console, result: Mapping[str, list[Path]], *, dry_run: bool = False
) -> None:
    verb = "Would create" if dry_run else "Created"
    replace_verb = "Would overwrite" if dry_run else "Overwrote"
    for path in result.get("created", []):
        console.print(f"[green]{verb}[/green] {path}")
    for path in result.get("overwritten", []):
        console.print(f"[yellow]{replace_verb}[/yellow] {path}")
    for path in result.get("skipped", []):
        console.print(f"[cyan]Skipped existing[/cyan] {path}")


def render_config_split_result(console: Console, result: Mapping[str, Any]) -> None:
    console.print(f"[green]Split dotclirc[/green] {result['fragments_dir']}")
    console.print(
        f"[cyan]Wrote[/cyan] {len(result['written'])} fragment(s), {result['host_count']} host(s)"
    )
    console.print(f"[cyan]Removed[/cyan] {result['legacy_path']}")


def render_registered_hosts(
    console: Console, hosts_data: Mapping[str, Mapping[str, Any]]
) -> None:
    table = Table(title="Registered Hosts")
    table.add_column("Host", style="bold")
    table.add_column("Enabled")
    table.add_column("User")
    table.add_column("IP")
    table.add_column("Port")
    table.add_column("Home")
    for host_name, metadata in sorted(hosts_data.items()):
        table.add_row(
            str(host_name),
            "yes" if metadata.get("enabled", True) else "no",
            str(metadata.get("user", "")),
            str(metadata.get("ip", "")),
            str(metadata.get("port", "")),
            str(metadata.get("home", "")),
        )
    console.print(table)


def render_host_metadata(
    console: Console, host_name: str, metadata: Mapping[str, Any]
) -> None:
    render_key_value_table(console, f"Host Metadata: {host_name}", metadata.items())


def render_host_info(
    console: Console,
    details: Mapping[str, Any],
    *,
    host_folder: Path,
    metadata: Mapping[str, Any] | None = None,
    metadata_status: str | None = None,
) -> None:
    current_host = str(details["resolved_host"])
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

    if metadata:
        for key, value in metadata.items():
            table.add_row(f"Metadata: {key}", str(value))
    elif metadata_status:
        table.add_row("Metadata", metadata_status)

    console.print(table)


def render_bin_rows(
    console: Console, rows: Iterable[Mapping[str, Any]], *, detailed: bool = False
) -> None:
    columns = [
        {"header": "Name", "key": "name", "style": "cyan"},
        {"header": "Scope", "key": "scope", "no_wrap": True},
        {"header": "Host", "key": "host", "no_wrap": True},
        {
            "header": "Enabled",
            "render": lambda row: "on" if row.get("enabled", True) else "off",
            "no_wrap": True,
        },
    ]
    if detailed:
        columns.extend(
            [
                {"header": "Type", "key": "asset_kind", "no_wrap": True},
                {
                    "header": "Path",
                    "render": lambda row: str(row.get("path") or ""),
                    "overflow": "ellipsis",
                },
                {
                    "header": "Exec",
                    "render": lambda row: (
                        "yes" if row.get("executable", False) else "no"
                    ),
                    "no_wrap": True,
                },
                {"header": "Language", "key": "language", "no_wrap": True},
                {"header": "Interpreter", "key": "interpreter", "overflow": "ellipsis"},
                {"header": "Completion", "key": "completion_status", "no_wrap": True},
                {
                    "header": "Completion Path",
                    "render": lambda row: str(row.get("completion_path") or ""),
                    "overflow": "ellipsis",
                },
                {
                    "header": "Backup",
                    "render": lambda row: "yes" if row.get("backup_local") else "no",
                    "no_wrap": True,
                },
                {"header": "Git", "key": "git_status", "overflow": "ellipsis"},
            ]
        )
    else:
        columns.extend(
            [
                {"header": "Language", "key": "language", "no_wrap": True},
                {"header": "Completion", "key": "completion_status", "no_wrap": True},
            ]
        )
    render_data_table(console, "Managed Binaries", columns, rows)


def render_bin_details(console: Console, name: str, row: Mapping[str, Any]) -> None:
    items = [
        (key, row.get(key, ""))
        for key in (
            "name",
            "scope",
            "host",
            "target_name",
            "description",
            "kind",
            "interpreter",
            "completion_status",
            "backup_local",
            "backup_git_safety_ref",
            "git_status",
        )
    ]
    items.extend(
        [
            ("asset_kind", row.get("asset_kind", "")),
            ("language", row.get("language", "")),
            ("aliases", ", ".join(row.get("aliases", []))),
            ("path", row.get("path") or ""),
            ("completion_path", row.get("completion_path") or ""),
        ]
    )
    render_key_value_table(console, f"Binary: {name}", items)


def render_completion_rows(
    console: Console,
    rows: Iterable[Mapping[str, Any]],
    *,
    host_name: str,
    context_name: str,
) -> None:
    render_data_table(
        console,
        f"Managed Completions ({host_name}:{context_name})",
        [
            {"header": "Name", "key": "name", "style": "cyan"},
            {"header": "Target", "key": "target_name", "no_wrap": True},
            {"header": "Scope", "key": "scope", "no_wrap": True},
            {"header": "Host", "key": "host", "no_wrap": True},
            {
                "header": "Enabled",
                "render": lambda row: "on" if row.get("enabled", True) else "off",
                "no_wrap": True,
            },
            {"header": "Kind", "key": "kind", "no_wrap": True},
            {"header": "Binary", "key": "binary", "no_wrap": True},
        ],
        rows,
    )


def render_completion_details(
    console: Console, name: str, row: Mapping[str, Any]
) -> None:
    render_key_value_table(console, f"Completion: {name}", list(row.items()))


def render_issue_list(
    console: Console, issues: Iterable[object], *, success_message: str
) -> None:
    issue_list = list(issues)
    if not issue_list:
        print_success(console, success_message)
        return
    for issue in issue_list:
        console.print(f"[yellow]{issue}[/yellow]")


def render_action_result(
    console: Console,
    action: str,
    *,
    name: object | None = None,
    detail: object | None = None,
) -> None:
    message = action
    if name not in {None, ""}:
        message = f"{message} {name}"
    if detail not in {None, ""}:
        message = f"{message} {detail}"
    print_success(console, message)


def render_zsh_render_outputs(console: Console, outputs: Mapping[str, str]) -> None:
    for name, content in outputs.items():
        console.print(f"[cyan]{name}[/cyan]")
        console.print(content)


def render_shell_asset_rows(
    console: Console,
    kind: str,
    rows: Iterable[Mapping[str, Any]],
    *,
    host_name: str,
    context_name: str,
) -> None:
    title_map = {
        "alias": "Aliases",
        "env": "Environment Variables",
        "function": "Functions",
    }
    detail_renderers = {
        "alias": lambda row: row.get("value", ""),
        "env": lambda row: (
            ("secret:" + row.get("secret_ref", ""))
            if row.get("is_secret")
            else row.get("value", "")
        ),
        "function": lambda row: (
            row.get("body", "").splitlines()[0] if row.get("body") else ""
        ),
    }
    render_data_table(
        console,
        f"{title_map[kind]} ({host_name}:{context_name})",
        [
            {"header": "Name", "key": "name", "style": "cyan"},
            {"header": "Scope", "key": "scope", "no_wrap": True},
            {"header": "Host", "key": "host", "no_wrap": True},
            {
                "header": "Enabled",
                "render": lambda row: "on" if row.get("enabled", True) else "off",
                "no_wrap": True,
            },
            {
                "header": "Active",
                "render": lambda row: (
                    "yes" if row.get("active_for_runtime", False) else "no"
                ),
                "no_wrap": True,
            },
            {
                "header": "Details",
                "render": detail_renderers[kind],
                "overflow": "ellipsis",
            },
        ],
        rows,
    )


def render_shell_asset_details(
    console: Console, kind: str, name: str, entry: Mapping[str, Any]
) -> None:
    render_key_value_table(console, f"{kind.title()}: {name}", entry.items())


def render_shell_asset_doctor(
    console: Console,
    kind: str,
    rows: Iterable[Mapping[str, Any]],
    *,
    host_name: str,
    context_name: str,
) -> None:
    render_data_table(
        console,
        f"{kind.title()} Doctor ({host_name}:{context_name})",
        [
            {"header": "Name", "key": "name", "style": "cyan"},
            {"header": "Scope", "key": "scope", "no_wrap": True},
            {"header": "Host", "key": "host", "no_wrap": True},
            {
                "header": "Problems",
                "render": lambda row: ", ".join(row["problems"]) or "ok",
                "overflow": "fold",
            },
        ],
        rows,
    )


def render_shell_asset_inventory(
    console: Console, kind: str, rows: Iterable[Mapping[str, Any]]
) -> None:
    render_data_table(
        console,
        f"{kind.title()} Inventory",
        [
            {"header": "Scope", "key": "scope", "no_wrap": True},
            {"header": "Host", "key": "host", "no_wrap": True},
            {
                "header": "Path",
                "render": lambda row: str(row.get("path", "")),
                "overflow": "ellipsis",
            },
            {
                "header": "Leftover",
                "render": lambda row: row.get("leftover", ""),
                "overflow": "fold",
            },
        ],
        rows,
    )


def render_text_sections(console: Console, sections: Iterable[tuple[str, str]]) -> None:
    for title, content in sections:
        console.print(f"[cyan]{title}[/cyan]")
        console.print(content)


def render_zinit_order(
    console: Console,
    rows: Iterable[Mapping[str, Any]],
    *,
    host_name: str,
    context_name: str,
) -> None:
    render_data_table(
        console,
        f"Zinit Order ({host_name}:{context_name})",
        [
            {"header": "Phase", "key": "phase", "no_wrap": True},
            {"header": "Group", "key": "group", "no_wrap": True},
            {
                "header": "Plugin",
                "render": lambda row: str(row.get("plugin", "")),
                "style": "cyan",
            },
            {
                "header": "Active",
                "render": lambda row: (
                    "yes" if row.get("active_for_host", False) else "no"
                ),
                "no_wrap": True,
            },
        ],
        rows,
    )


def render_zinit_why(
    console: Console, info: Mapping[str, Any], *, host_name: str, context_name: str
) -> None:
    render_key_value_table(
        console, f"Zinit Why ({host_name}:{context_name})", info.items()
    )


def render_zinit_completion_plugins(
    console: Console,
    rows: Iterable[Mapping[str, Any]],
    *,
    host_name: str,
    context_name: str,
) -> None:
    filtered_rows = [
        row
        for row in rows
        if row.get("active_for_host")
        and (
            "completion" in str(row.get("group", ""))
            or "comp" in str(row.get("plugin", ""))
            or "fzf-tab" in str(row.get("plugin", ""))
        )
    ]
    render_data_table(
        console,
        f"Zinit Completion Plugins ({host_name}:{context_name})",
        [
            {"header": "Group", "key": "group", "no_wrap": True},
            {
                "header": "Plugin",
                "render": lambda row: str(row.get("plugin", "")),
                "style": "cyan",
            },
            {"header": "Phase", "key": "phase", "no_wrap": True},
        ],
        filtered_rows,
    )


def render_tool_doctor(
    console: Console,
    rows: Iterable[Mapping[str, Any]],
    *,
    host_name: str,
    context_name: str,
) -> None:
    render_data_table(
        console,
        f"Tool Doctor ({host_name}:{context_name})",
        [
            {"header": "Name", "key": "name", "style": "cyan"},
            {
                "header": "Available",
                "render": lambda row: "yes" if row.get("available", False) else "no",
                "no_wrap": True,
            },
            {
                "header": "Active",
                "render": lambda row: (
                    "yes" if row.get("active_for_host", False) else "no"
                ),
                "no_wrap": True,
            },
            {
                "header": "Problems",
                "render": lambda row: ", ".join(row.get("problems", [])) or "ok",
                "overflow": "fold",
            },
        ],
        rows,
    )


def render_tool_availability(
    console: Console,
    rows: Iterable[Mapping[str, Any]],
    *,
    host_name: str,
    context_name: str,
) -> None:
    render_data_table(
        console,
        f"Tool Availability ({host_name}:{context_name})",
        [
            {"header": "Name", "key": "name", "style": "cyan"},
            {
                "header": "Available",
                "render": lambda row: "yes" if row.get("available", False) else "no",
                "no_wrap": True,
            },
            {
                "header": "Active",
                "render": lambda row: (
                    "yes" if row.get("active_for_host", False) else "no"
                ),
                "no_wrap": True,
            },
        ],
        rows,
    )
