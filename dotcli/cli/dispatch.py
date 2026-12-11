"""Thin command dispatch helpers for CLI-only presentation."""

from __future__ import annotations

import argparse
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.table import Table as _Table

from dotcli.asset_transactions import FilesystemTransaction
from dotcli.cli.presenters import (
    print_cancelled,
    print_success,
    render_action_result,
    render_bin_details,
    render_bin_rows,
    render_completion_details,
    render_completion_rows,
    render_config_split_result,
    render_host_info,
    render_host_metadata,
    render_host_scaffold_result,
    render_issue_list,
    render_registered_hosts,
    render_shell_asset_details,
    render_shell_asset_doctor,
    render_shell_asset_inventory,
    render_shell_asset_rows,
    render_text_sections,
    render_tool_availability,
    render_tool_doctor,
    render_zinit_completion_plugins,
    render_zinit_order,
    render_zinit_why,
    render_zsh_render_outputs,
)
from dotcli.cli.presenters import (
    render_key_value_table as _render_key_value_table,
)
from dotcli.cli.symlinks import (
    apply_cli_symlink_plan,
    plan_cli_symlinks,
    render_cli_symlink_info,
    render_cli_symlink_result,
)
from dotcli.dotclirc_manager import (
    dotclirc_dir,
    dotclirc_fragments_exist,
    remove_dotclirc_host_fragment,
    save_dotclirc,
    save_dotclirc_fragment,
    split_dotclirc,
)
from dotcli.dotclirc_manager import (
    load_dotclirc as _load_dotclirc,
)
from dotcli.errors import NotFoundError
from dotcli.execution_progress import (
    declare_plan,
    local_operation,
    local_unit,
)
from dotcli.paths import (
    DOTFILES_DIR,
    config_file,
    legacy_config_files,
    zsh_plugins_file,
)
from dotcli.paths import (
    generated_shell_dir as _generated_shell_dir,
)
from dotcli.results import OperationResult as _OperationResult
from dotcli.results import operation_exit_code
from dotcli.runtime_context import runtime_path
from dotcli.services.hosts import (
    load_hosts_manifest,
    metadata_from_values,
    plan_host_scaffold,
    register_host,
    remove_host,
    write_hosts_manifest,
)

# Preserve established module-level imports for existing callers.
OperationResult = _OperationResult
Table = _Table
generated_shell_dir = _generated_shell_dir
load_dotclirc = _load_dotclirc
render_key_value_table = _render_key_value_table


DOCTOR_FAILURE_EXIT = 5


def doctor_rows_exit_code(rows: Iterable[Mapping[str, Any]]) -> int:
    """Return a failure status when any doctor row reports problems."""
    for row in rows:
        problems = row.get("problems", [])
        if problems:
            return DOCTOR_FAILURE_EXIT
    return 0


def doctor_issues_exit_code(issues: Iterable[object]) -> int:
    """Return a failure status when an issue-style doctor reports entries."""
    return DOCTOR_FAILURE_EXIT if list(issues) else 0


def require_known_resource_name(
    name: str | None, known_names: Iterable[object], kind: str
) -> None:
    """Fail fast for named doctor lookups before expensive deep inventories."""
    requested = str(name or "").strip()
    if not requested:
        return
    if requested not in {str(item) for item in known_names}:
        raise NotFoundError(f"{kind} not found: {requested}")


def handle_config_command(
    args: argparse.Namespace, *, console: Console, parser: argparse.ArgumentParser
) -> int | None:
    sub = getattr(args, "config_command", None)
    if sub in {"effective", "desired"}:
        import json

        from dotcli.exit_codes import NOT_FOUND, VALIDATION_ERROR

        if sub == "desired":
            from dotcli.desired_state import inspect_desired_state

            handler = inspect_desired_state
        else:
            from dotcli.effective_config import inspect_effective_configuration

            handler = inspect_effective_configuration
        result = handler(args.host, args.context)
        print(json.dumps(result, indent=2), file=console.file)
        if result["status"] == "not_found":
            return NOT_FOUND
        return 0 if result["status"] == "valid" else VALIDATION_ERROR
    if sub in {"schema", "validate"}:
        import json

        from dotcli.config_schemas import inspect_configurations, schema_catalog
        from dotcli.exit_codes import NOT_FOUND, VALIDATION_ERROR

        handler = schema_catalog if sub == "schema" else inspect_configurations
        result = handler(args.kind, version=args.schema_version)
        print(json.dumps(result, indent=2), file=console.file)
        if sub == "validate":
            if result["invalid_count"]:
                return VALIDATION_ERROR
            if not result["valid_count"]:
                return NOT_FOUND
        return 0
    if sub == "split-dotclirc":
        result = local_operation(
            split_dotclirc,
            force=bool(getattr(args, "force", False)),
            path=Path(config_file()),
            legacy_paths=legacy_config_files(),
        )
        render_config_split_result(console, result)
        return None
    parser.print_help()
    return None


def handle_host_command(
    args: argparse.Namespace,
    *,
    console: Console,
    parser: argparse.ArgumentParser,
    get_current_host,
    load_dotclirc_manifest,
    ensure_dotclirc_host_block,
    open_in_editor,
    dotfiles_dir: Path,
    hosts_manifest_path: Path,
    legacy_hosts_paths: list[Path],
) -> int | None:
    sub = getattr(args, "host_command", None)
    hosts_path, hosts_data = load_hosts_manifest(
        hosts_manifest_path, legacy_hosts_paths
    )

    if sub == "list":
        render_registered_hosts(console, hosts_data)
        return None

    if sub == "show":
        host_name = args.host or get_current_host()
        metadata = hosts_data.get(host_name)
        if not isinstance(metadata, dict):
            raise NotFoundError(f"Host not found: {host_name}")
        render_host_metadata(console, host_name, metadata)
        return None

    if sub == "add":
        host_name = args.host
        config_path, config_data = load_dotclirc_manifest()
        metadata = metadata_from_values(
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
        updated_hosts = register_host(
            hosts_data=hosts_data,
            host_name=host_name,
            metadata=metadata,
            update=bool(getattr(args, "update", False)),
            force=bool(getattr(args, "force", False)),
        )
        ensure_dotclirc_host_block(config_data, host_name)
        scaffold_result = plan_host_scaffold(
            host_name,
            dotfiles_dir=dotfiles_dir,
            force=bool(getattr(args, "force", False)),
            dry_run=bool(getattr(args, "dry_run", False)),
        )
        if getattr(args, "dry_run", False):
            console.print(
                f"[green]Would register host[/green] {host_name} in {hosts_path}"
            )
            console.print(
                f"[green]Would write[/green] {dotclirc_dir(config_path) / 'hosts' / f'{host_name}.yaml'} with the minimal host block"
            )
            render_host_scaffold_result(console, scaffold_result, dry_run=True)
            return None
        write_hosts_manifest(hosts_path, updated_hosts)
        fragment_path = save_dotclirc_fragment(
            config_data, "host", host_name, config_path
        )
        console.print(f"[green]Registered host[/green] {host_name}")
        if getattr(args, "verbose", False):
            console.print(f"[cyan]Updated[/cyan] {hosts_path}")
            console.print(f"[cyan]Updated[/cyan] {fragment_path}")
        render_host_scaffold_result(console, scaffold_result, dry_run=False)
        return None

    if sub == "remove":
        host_name = args.host
        config_path, config_data = load_dotclirc_manifest()
        host_entries = config_data.get("hosts", {}) or {}
        in_hosts_manifest = host_name in hosts_data
        in_dotclirc = isinstance(host_entries, dict) and host_name in host_entries
        if not in_hosts_manifest and not in_dotclirc:
            if not bool(getattr(args, "if_exists", False)):
                raise NotFoundError(f"Host not found: {host_name}")
            console.print(f"[yellow]Host already absent[/yellow] {host_name}")
            return 0

        updated_hosts = (
            remove_host(hosts_data=hosts_data, host_name=host_name)
            if in_hosts_manifest
            else {name: dict(value) for name, value in hosts_data.items()}
        )
        if isinstance(host_entries, dict):
            host_entries.pop(host_name, None)
        if getattr(args, "dry_run", False):
            console.print(f"[green]Would remove host registration[/green] {host_name}")
            console.print(
                f"[green]Would remove Dotclirc host state[/green] {host_name}"
            )
            return 0

        write_hosts_manifest(hosts_path, updated_hosts)
        if dotclirc_fragments_exist(config_path):
            try:
                removed_fragment = remove_dotclirc_host_fragment(host_name, config_path)
            except FileNotFoundError:
                removed_fragment = (
                    dotclirc_dir(config_path) / "hosts" / f"{host_name}.yaml"
                )
        else:
            save_dotclirc(config_data, config_path)
            removed_fragment = dotclirc_dir(config_path) / "hosts" / f"{host_name}.yaml"
        console.print(f"[green]Removed host registration[/green] {host_name}")
        console.print(f"[cyan]Removed dotclirc host fragment[/cyan] {removed_fragment}")
        host_dir = runtime_path("dotfiles", DOTFILES_DIR) / host_name
        if host_dir.exists():
            console.print(f"[yellow]Scaffold left intact[/yellow] {host_dir}")
        return 0

    if sub == "edit":
        host_name = getattr(args, "host", None)
        if host_name and host_name not in hosts_data:
            raise NotFoundError(f"Host not found: {host_name}")
        from dotcli.config_io import edit_yaml_config
        from dotcli.config_validation import validate_hosts_config

        local_operation(
            edit_yaml_config, hosts_path, open_in_editor, validate_hosts_config
        )
        return None

    parser.print_help()
    return None


def handle_symlinks_command(
    args: argparse.Namespace, *, console: Console, parser: argparse.ArgumentParser
) -> int | None:
    sub = getattr(args, "symlinks_command", None)
    if sub == "info":
        summary, _ = plan_cli_symlinks(
            host=getattr(args, "host", None),
            all_hosts=bool(getattr(args, "all", False)),
        )
        render_cli_symlink_info(console, summary=summary)
        return 0
    if sub == "create":
        summary, plan = plan_cli_symlinks(
            host=getattr(args, "host", None),
            all_hosts=bool(getattr(args, "all", False)),
        )
        mutation = apply_cli_symlink_plan(
            plan,
            dry_run=bool(getattr(args, "dry_run", False)),
            force=bool(getattr(args, "force", False)),
        )
        if not bool(getattr(args, "quiet", False)):
            if bool(getattr(args, "verbose", False)):
                render_cli_symlink_result(
                    console, summary=summary, mutation=mutation, verbose=True
                )
            else:
                render_cli_symlink_result(console, summary=summary, mutation=mutation)
        return 0 if bool(mutation.get("ok", mutation.get("errors", 0) == 0)) else 5
    parser.print_help()
    return 0


def handle_host_info_command(
    *,
    console: Console,
    host_detection_details_fn,
    dotfiles_dir: Path,
    hosts_manifest_path_fn,
    legacy_hosts_paths_fn,
    load_yaml_with_legacy_migration_fn,
) -> int | None:
    details = host_detection_details_fn()
    current_host = details["resolved_host"]
    host_folder = dotfiles_dir / current_host

    metadata: dict | None = None
    metadata_status: str | None = None
    hosts_yaml_path = Path(hosts_manifest_path_fn())
    if hosts_yaml_path.exists():
        try:
            all_metadata = load_yaml_with_legacy_migration_fn(
                hosts_yaml_path, legacy_hosts_paths_fn()
            )
            loaded_metadata = all_metadata.get(current_host, {})
            if loaded_metadata:
                metadata = loaded_metadata
            else:
                metadata_status = "No metadata found for this host"
        except (OSError, RuntimeError, TypeError, ValueError, AttributeError):
            metadata_status = "Error reading hosts.yaml"
    else:
        metadata_status = "hosts.yaml not found"

    render_host_info(
        console,
        details,
        host_folder=host_folder,
        metadata=metadata,
        metadata_status=metadata_status,
    )
    return None


def handle_generate_command(
    args: argparse.Namespace, *, generate_main_fn
) -> int | None:
    generate_main_fn(args)
    return None


def handle_apply_command(args: argparse.Namespace, *, apply_main_fn) -> int | None:
    apply_main_fn(args)
    return None


def handle_prune_command(args: argparse.Namespace, *, prune_backups_fn) -> int | None:
    dotfiles_dir = Path(
        getattr(args, "dotfiles_dir", None) or runtime_path("dotfiles", DOTFILES_DIR)
    )
    result = prune_backups_fn(
        dotfiles_dir,
        verbose=getattr(args, "verbose", False),
        quiet=getattr(args, "quiet", False),
    )
    return operation_exit_code(result)


def handle_rsync_command(
    args: argparse.Namespace,
    *,
    parser: argparse.ArgumentParser,
    rsync_sync_main_fn,
    rsync_exec_main_fn,
) -> int | None:
    sub = getattr(args, "rsync_command", None)
    if sub == "sync":
        return operation_exit_code(rsync_sync_main_fn(args))
    if sub == "exec":
        return operation_exit_code(rsync_exec_main_fn(args))
    parser.print_help()
    return None


def handle_git_command(
    args: argparse.Namespace,
    *,
    parser: argparse.ArgumentParser,
    git_push_main_fn,
    git_pull_main_fn,
    git_status_main_fn,
    resolve_conflicts_main_fn,
) -> int | None:
    sub = getattr(args, "git_command", None)
    if sub == "push":
        return operation_exit_code(git_push_main_fn(args))
    if sub == "pull":
        return operation_exit_code(git_pull_main_fn(args))
    if sub == "status":
        return operation_exit_code(git_status_main_fn(args))
    if sub == "resolve":
        return operation_exit_code(resolve_conflicts_main_fn(args))
    if sub in {"recovery", "continue"}:
        import json

        from dotcli.execution_progress import declare_plan, execute_unit
        from dotcli.git_recovery import continue_recovery, inspect_recovery

        if sub == "recovery":
            print(json.dumps(inspect_recovery(), indent=2))
            return 0
        declare_plan(("local", 1))
        result = execute_unit(
            "local",
            lambda: continue_recovery(args.review, approved=args.yes),
            succeeded=lambda value: value["status"] == "completed",
        )
        print(json.dumps(result, indent=2))
        return 0 if result["status"] == "completed" else 5

    parser.print_help()
    return None


def _edit_paths(editor, paths):
    for path in paths:
        editor(path)


def handle_completion_command(
    args: argparse.Namespace,
    *,
    console: Console,
    parser: argparse.ArgumentParser,
    resolve_runtime,
    managed_completion_rows_fn,
    render_table,
    completion_names_fn,
    pick_or_prompt_name,
    guarded,
    show_completion_fn,
    render_kv_table,
    add_completion_fn,
    open_in_editor,
    edit_completion_targets_fn,
    remove_completion_fn,
    move_completion_fn,
    rename_completion_fn,
    set_completion_enabled_fn,
    set_completions_enabled_fn=None,
    generate_managed_completion_fn=None,
    managed_completion_doctor_fn,
    completion_inventory_fn,
    checklist_options,
    run_fzf_multi,
    run_fzf,
) -> int | None:
    runtime = resolve_runtime(
        getattr(args, "host", None), getattr(args, "context", None)
    )
    host_name = runtime["host"]
    context_name = runtime["context"]
    sub = getattr(args, "completion_command", None) or "list"
    if sub == "list":
        rows = managed_completion_rows_fn(
            scope=getattr(args, "scope", None), host=host_name, context=context_name
        )
        render_completion_rows(
            console, rows, host_name=host_name, context_name=context_name
        )
        return None
    if sub == "show":
        args.name = pick_or_prompt_name(
            args.name,
            prompt_label="completion",
            options=completion_names_fn(),
            input_prompt="Enter completion name: ",
        )
        if not args.name:
            console.print("[yellow]No completion selected[/yellow]")
            return None
        row = guarded(show_completion_fn, args.name)["row"]
        render_completion_details(console, args.name, row)
        return None
    if sub == "add":
        args.name = pick_or_prompt_name(
            args.name,
            prompt_label="completion name",
            input_prompt="Enter completion name: ",
        )
        if not args.name:
            console.print("[yellow]Completion add cancelled[/yellow]")
            return None
        if not getattr(args, "target_name", None):
            args.target_name = input("Enter command target name: ").strip()
        if not args.target_name:
            console.print("[yellow]Completion add cancelled[/yellow]")
            return None
        declare_plan(("local", 2))
        result = local_unit(
            guarded,
            add_completion_fn,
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
        local_unit(open_in_editor, result["path"])
        print_success(console, f"Added completion {result['name']} -> {result['path']}")
        return None
    if sub == "edit":
        args.name = pick_or_prompt_name(
            args.name,
            prompt_label="completion",
            options=completion_names_fn(),
            input_prompt="Enter completion name: ",
        )
        if not args.name:
            console.print("[yellow]No completion selected[/yellow]")
            return None
        declare_plan(("local", 2))
        paths = local_unit(guarded, edit_completion_targets_fn, args.name)
        local_unit(_edit_paths, open_in_editor, paths)
        return None
    if sub == "remove":
        args.name = pick_or_prompt_name(
            args.name,
            prompt_label="completion",
            options=completion_names_fn(),
            input_prompt="Enter completion name: ",
        )
        if not args.name:
            console.print("[yellow]No completion selected[/yellow]")
            return None
        result = local_operation(guarded, remove_completion_fn, args.name)
        print_success(console, f"Removed completion {result['name']}")
        return None
    if sub == "move":
        args.name = pick_or_prompt_name(
            args.name,
            prompt_label="completion",
            options=completion_names_fn(),
            input_prompt="Enter completion name: ",
        )
        if not args.name:
            console.print("[yellow]No completion selected[/yellow]")
            return None
        if not getattr(args, "to", None):
            choice = run_fzf_multi(["common", "host"], "Move completion to scope: ")
            args.to = choice[0] if isinstance(choice, list) else choice
        if not args.to:
            console.print("[yellow]Completion move cancelled[/yellow]")
            return None
        result = local_operation(
            guarded,
            move_completion_fn,
            args.name,
            scope=args.to,
            host=host_name if args.to == "host" else getattr(args, "host", None),
        )
        print_success(
            console,
            f"Moved completion {result['name']} -> {result['scope']} {result['host']}",
        )
        return None
    if sub == "rename":
        args.name = pick_or_prompt_name(
            args.name,
            prompt_label="completion",
            options=completion_names_fn(),
            input_prompt="Enter completion name: ",
        )
        if not args.name:
            console.print("[yellow]No completion selected[/yellow]")
            return None
        if not getattr(args, "new_name", None):
            args.new_name = input("Enter new completion name: ").strip()
        if not args.new_name:
            console.print("[yellow]Completion rename cancelled[/yellow]")
            return None
        result = local_operation(
            guarded, rename_completion_fn, args.name, args.new_name
        )
        print_success(
            console, f"Renamed completion {result['name']} -> {result['new_name']}"
        )
        return None
    if sub in {"enable", "disable", "toggle"}:
        args.name = pick_or_prompt_name(
            args.name,
            prompt_label="completion",
            options=completion_names_fn(),
            input_prompt="Enter completion name: ",
        )
        if not args.name:
            console.print("[yellow]No completion selected[/yellow]")
            return None
        if sub == "toggle":
            result = local_operation(
                guarded, set_completion_enabled_fn, args.name, toggle=True
            )
        elif sub == "enable":
            result = local_operation(
                guarded, set_completion_enabled_fn, args.name, enabled=True
            )
        else:
            result = local_operation(
                guarded, set_completion_enabled_fn, args.name, enabled=False
            )
        console.print(
            f"[green]Updated completion[/green] {result['name']} enabled={result['enabled']}"
        )
        return None
    if sub == "generate":
        args.name = pick_or_prompt_name(
            args.name,
            prompt_label="completion",
            options=completion_names_fn(),
            input_prompt="Enter completion name: ",
        )
        if not args.name:
            console.print("[yellow]No completion selected[/yellow]")
            return None
        result = local_operation(guarded, generate_managed_completion_fn, args.name)
        print_success(
            console, f"Generated completion {result['name']} -> {result['path']}"
        )
        return None
    if sub == "doctor":
        requested_name = getattr(args, "name", None)
        if requested_name:
            require_known_resource_name(
                requested_name, guarded(completion_names_fn), "Completion"
            )
        rows = list(
            guarded(
                managed_completion_doctor_fn,
                requested_name,
                scope=getattr(args, "scope", None),
                host=host_name,
                context=context_name,
            )
        )
        render_table(
            f"Completion Doctor ({host_name}:{context_name})",
            [
                {"header": "Name", "key": "name", "style": "cyan"},
                {"header": "Target", "key": "target_name", "no_wrap": True},
                {"header": "Binary", "key": "binary", "no_wrap": True},
                {
                    "header": "Problems",
                    "render": lambda row: ", ".join(row["problems"]) or "ok",
                    "overflow": "fold",
                },
            ],
            rows,
            narrow_headers={"Name", "Target", "Problems"},
        )
        return doctor_rows_exit_code(rows)
    if sub == "inventory":
        rows = completion_inventory_fn(
            scope=getattr(args, "scope", None), host=host_name
        )
        render_table(
            "Completion Inventory",
            [
                {"header": "Kind", "key": "kind", "no_wrap": True},
                {"header": "Name", "key": "name", "style": "cyan"},
                {"header": "Scope", "key": "scope", "no_wrap": True},
                {"header": "Host", "key": "host", "no_wrap": True},
                {
                    "header": "Path",
                    "render": lambda row: str(row["path"]),
                    "overflow": "ellipsis",
                },
            ],
            rows,
            narrow_headers={"Kind", "Name", "Path"},
        )
        return None
    if sub == "checklist":
        names = list(getattr(args, "names", []) or [])
        if not names:
            rows = managed_completion_rows_fn(
                scope=getattr(args, "scope", None), host=host_name, context=context_name
            )
            options, mapping = checklist_options(rows, "name")
            names = [
                mapping[item]
                for item in run_fzf_multi(
                    options, "Toggle completions (TAB to select): "
                )
                if item in mapping
            ]
        if names:
            if set_completions_enabled_fn is not None:
                local_operation(set_completions_enabled_fn, names, toggle=True)
            else:
                declare_plan(("local", len(names)))
                for name in names:
                    local_unit(set_completion_enabled_fn, name, toggle=True)
        console.print(f"[green]Toggled completions[/green] count={len(names)}")
        return None
    parser.print_help()
    return None


def handle_bin_command(
    args: argparse.Namespace,
    *,
    console: Console,
    parser: argparse.ArgumentParser,
    resolve_runtime,
    render_table,
    render_kv_table,
    pick_or_prompt_name,
    run_fzf,
    run_fzf_multi,
    checklist_options,
    guarded,
    open_in_editor,
    default_interpreters,
    binary_rows_fn,
    binary_names_fn,
    show_binary_fn,
    add_binary_fn,
    import_binary_fn,
    edit_binary_targets_fn,
    remove_binary_fn,
    move_binary_fn,
    rename_binary_fn,
    set_binary_enabled_fn,
    set_binaries_enabled_fn=None,
    backup_binary_fn=None,
    restore_binary_fn,
    binary_doctor_fn,
    inventory_rows_fn,
    completion_inventory_fn,
) -> int | None:
    runtime = resolve_runtime(getattr(args, "host", None), None)
    host_name = runtime["host"]
    sub = getattr(args, "bin_command", None) or "list"

    if sub == "list":
        rows = binary_rows_fn(
            scope=getattr(args, "scope", None),
            host=host_name,
            unmanaged=getattr(args, "unmanaged", False),
            include_completion_assets=getattr(args, "include_completion_assets", False),
            include_git_status=getattr(args, "detailed", False),
        )
        render_bin_rows(console, rows, detailed=bool(getattr(args, "detailed", False)))
        return None

    if sub == "show":
        args.name = pick_or_prompt_name(
            args.name,
            prompt_label="binary",
            options=binary_names_fn(),
            input_prompt="Enter binary name: ",
        )
        if not args.name:
            console.print("[yellow]No binary selected[/yellow]")
            return None
        info = guarded(show_binary_fn, args.name)
        row = info["row"]
        render_bin_details(console, args.name, row)
        return None

    if sub == "add":
        args.name = pick_or_prompt_name(
            args.name, prompt_label="binary name", input_prompt="Enter binary name: "
        )
        if not args.name:
            console.print("[yellow]Binary add cancelled[/yellow]")
            return None
        if not getattr(args, "interpreter", None):
            selected = run_fzf(
                ["<none>", *default_interpreters], "Select interpreter: "
            )
            if selected and selected != "<none>":
                args.interpreter = selected
        declare_plan(("local", 2))
        result = local_unit(
            guarded,
            add_binary_fn,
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
        local_unit(
            _edit_paths,
            open_in_editor,
            [
                result["path"],
                *([result["completion_path"]] if result.get("completion_path") else []),
            ],
        )
        print_success(console, f"Added binary {result['name']} -> {result['path']}")
        return None

    if sub == "import":
        result = local_operation(
            import_binary_fn,
            Path(args.path),
            name=getattr(args, "name", None),
            description=getattr(args, "description", ""),
            tags=list(getattr(args, "tags", []) or []),
        )
        print_success(console, f"Imported binary {result['name']} -> {result['path']}")
        return None

    if sub == "edit":
        args.name = pick_or_prompt_name(
            args.name,
            prompt_label="binary",
            options=binary_names_fn(),
            input_prompt="Enter binary name: ",
        )
        if not args.name:
            console.print("[yellow]No binary selected[/yellow]")
            return None
        declare_plan(("local", 2))
        paths = local_unit(
            guarded,
            edit_binary_targets_fn,
            args.name,
            completion=getattr(args, "completion", False),
        )
        local_unit(_edit_paths, open_in_editor, paths)
        return None

    if sub == "remove":
        args.name = pick_or_prompt_name(
            args.name,
            prompt_label="binary",
            options=binary_names_fn(),
            input_prompt="Enter binary name: ",
        )
        if not args.name:
            console.print("[yellow]No binary selected[/yellow]")
            return None
        result = local_operation(guarded, remove_binary_fn, args.name)
        print_success(console, f"Removed binary {result['name']}")
        if result.get("git_safety_ref"):
            console.print(f"[cyan]Git safety ref[/cyan] {result['git_safety_ref']}")
        return None

    if sub == "move":
        args.name = pick_or_prompt_name(
            args.name,
            prompt_label="binary",
            options=binary_names_fn(),
            input_prompt="Enter binary name: ",
        )
        if not args.name:
            console.print("[yellow]No binary selected[/yellow]")
            return None
        if not getattr(args, "to", None):
            args.to = run_fzf(["common", "host"], "Move binary to scope: ")
        if not args.to:
            console.print("[yellow]Binary move cancelled[/yellow]")
            return None
        result = local_operation(
            guarded,
            move_binary_fn,
            args.name,
            scope=args.to,
            host=host_name if args.to == "host" else getattr(args, "host", None),
        )
        print_success(
            console,
            f"Moved binary {result['name']} -> {result['scope']} {result['host']}",
        )
        return None

    if sub == "rename":
        args.name = pick_or_prompt_name(
            args.name,
            prompt_label="binary",
            options=binary_names_fn(),
            input_prompt="Enter binary name: ",
        )
        if not args.name:
            console.print("[yellow]No binary selected[/yellow]")
            return None
        if not getattr(args, "new_name", None):
            args.new_name = input("Enter new binary name: ").strip()
        if not args.new_name:
            console.print("[yellow]Binary rename cancelled[/yellow]")
            return None
        result = local_operation(guarded, rename_binary_fn, args.name, args.new_name)
        print_success(
            console, f"Renamed binary {result['name']} -> {result['new_name']}"
        )
        return None

    if sub in {"enable", "disable", "toggle"}:
        args.name = pick_or_prompt_name(
            args.name,
            prompt_label="binary",
            options=binary_names_fn(),
            input_prompt="Enter binary name: ",
        )
        if not args.name:
            console.print("[yellow]No binary selected[/yellow]")
            return None
        if sub == "toggle":
            result = local_operation(
                guarded, set_binary_enabled_fn, args.name, toggle=True
            )
        elif sub == "enable":
            result = local_operation(
                guarded, set_binary_enabled_fn, args.name, enabled=True
            )
        else:
            result = local_operation(
                guarded, set_binary_enabled_fn, args.name, enabled=False
            )
        console.print(
            f"[green]Updated binary[/green] {result['name']} enabled={result['enabled']}"
        )
        return None

    if sub == "backup":
        args.name = pick_or_prompt_name(
            args.name,
            prompt_label="binary",
            options=binary_names_fn(),
            input_prompt="Enter binary name: ",
        )
        if not args.name:
            console.print("[yellow]No binary selected[/yellow]")
            return None
        result = local_operation(
            guarded, backup_binary_fn, args.name, include_git_safety=False
        )
        print_success(
            console, f"Backed up binary {result['name']} -> {result['backup_path']}"
        )
        if result.get("git_safety_ref"):
            console.print(f"[cyan]Git safety ref[/cyan] {result['git_safety_ref']}")
        return None

    if sub == "restore":
        args.name = pick_or_prompt_name(
            args.name,
            prompt_label="binary",
            options=binary_names_fn(),
            input_prompt="Enter binary name: ",
        )
        if not args.name:
            console.print("[yellow]No binary selected[/yellow]")
            return None
        result = local_operation(guarded, restore_binary_fn, args.name)
        console.print(
            f"[green]Restored binary[/green] {result['name']} from {result['backup_path']}"
        )
        return None

    if sub == "doctor":
        requested_name = getattr(args, "name", None)
        if requested_name:
            require_known_resource_name(
                requested_name, guarded(binary_names_fn), "Binary"
            )
        rows = list(guarded(binary_doctor_fn, requested_name))
        render_table(
            "Binary Doctor",
            [
                {"header": "Name", "key": "name", "style": "cyan"},
                {"header": "Type", "key": "asset_kind", "no_wrap": True},
                {"header": "Scope", "key": "scope", "no_wrap": True},
                {"header": "Host", "key": "host", "no_wrap": True},
                {
                    "header": "Problems",
                    "render": lambda row: ", ".join(row["problems"]) or "ok",
                    "overflow": "fold",
                },
            ],
            rows,
            narrow_headers={"Name", "Type", "Problems"},
        )
        return doctor_rows_exit_code(rows)

    if sub == "inventory":
        rows = inventory_rows_fn(
            kind="all", scope=getattr(args, "scope", None), host=host_name
        )
        render_table(
            "Binary Inventory",
            [
                {"header": "Kind", "key": "kind", "no_wrap": True},
                {"header": "Name", "key": "name", "style": "cyan"},
                {"header": "Scope", "key": "scope", "no_wrap": True},
                {"header": "Host", "key": "host", "no_wrap": True},
                {
                    "header": "Path",
                    "render": lambda row: str(row["path"] or ""),
                    "overflow": "ellipsis",
                },
            ],
            rows,
            narrow_headers={"Kind", "Name"},
        )
        return None

    if sub == "orphaned":
        rows = completion_inventory_fn(
            scope=getattr(args, "scope", None), host=host_name
        )
        render_table(
            "Orphaned Completions",
            [
                {"header": "Name", "key": "name", "style": "cyan"},
                {"header": "Scope", "key": "scope", "no_wrap": True},
                {"header": "Host", "key": "host", "no_wrap": True},
                {
                    "header": "Path",
                    "render": lambda row: str(row["path"]),
                    "overflow": "ellipsis",
                },
            ],
            rows,
            narrow_headers={"Name", "Scope"},
        )
        return None

    if sub == "checklist":
        names = list(getattr(args, "names", []) or [])
        if not names:
            rows = binary_rows_fn(
                host=host_name,
                include_completion_assets=getattr(
                    args, "include_completion_assets", False
                ),
            )
            options = []
            mapping = {}
            for row in rows:
                state = "on" if row["enabled"] else "off"
                scope_label = (
                    row["scope"] if not row["host"] else f"{row['scope']}:{row['host']}"
                )
                label = f"[{state}] {row['name']} ({scope_label}, completion={row['completion_status']})"
                options.append(label)
                mapping[label] = row["name"]
            selected = run_fzf_multi(options, "Toggle binaries (TAB to select): ")
            names = [mapping[item] for item in selected if item in mapping]
        updated = []
        if names:
            if set_binaries_enabled_fn is not None:
                updated = local_operation(set_binaries_enabled_fn, names, toggle=True)
            else:
                declare_plan(("local", len(names)))
                updated = [
                    local_unit(set_binary_enabled_fn, name, toggle=True)
                    for name in names
                ]
        console.print(f"[green]Toggled binaries[/green] count={len(updated)}")
        return None

    if sub == "shadow-map":
        rows = inventory_rows_fn(kind="shadow-map")
        render_table(
            "Binary Shadow Map",
            [
                {"header": "Command", "key": "name", "style": "cyan"},
                {
                    "header": "Providers",
                    "render": lambda row: ", ".join(row.get("providers", [])),
                    "overflow": "fold",
                },
            ],
            rows,
            narrow_headers={"Command", "Providers"},
        )
        return None

    parser.print_help()
    return None


def handle_tool_command(
    args: argparse.Namespace,
    *,
    console: Console,
    parser: argparse.ArgumentParser,
    resolve_runtime,
    render_table,
    tool_rows_fn,
    pick_or_prompt_name,
    guarded,
    tool_show_fn,
    render_kv_table,
    add_tool_fn,
    open_in_editor,
    tools_file_fn,
    remove_tool_fn,
    set_tool_enabled_fn,
    sync_tool_init_fn,
    run_tool_lifecycle_fn,
    tool_doctor_fn,
    checklist_options,
    run_fzf_multi,
    run_fzf,
) -> int | None:
    requested_host = getattr(args, "host", None)
    requested_context = getattr(args, "context", None)
    runtime = resolve_runtime(requested_host, requested_context)
    host_name = runtime["host"]
    context_name = runtime["context"]
    sub = getattr(args, "tool_command", None) or "list"
    if sub == "list":
        render_table(
            f"Tools ({host_name}:{context_name})",
            [
                {"header": "Name", "key": "name", "style": "cyan"},
                {
                    "header": "Enabled",
                    "render": lambda row: "on" if row.get("enabled", True) else "off",
                    "no_wrap": True,
                },
                {"header": "Phase", "key": "phase", "no_wrap": True},
                {
                    "header": "Order",
                    "render": lambda row: row["order"],
                    "justify": "right",
                    "no_wrap": True,
                },
                {
                    "header": "Available",
                    "render": lambda row: "yes" if row["available"] else "no",
                    "no_wrap": True,
                },
                {
                    "header": "Active",
                    "render": lambda row: "yes" if row["active_for_host"] else "no",
                    "no_wrap": True,
                },
            ],
            tool_rows_fn(host_name, context_name),
            narrow_headers={"Name", "Enabled", "Available", "Active"},
        )
        return None
    if sub == "show":
        args.name = pick_or_prompt_name(
            args.name,
            prompt_label="tool",
            options=[str(row["name"]) for row in tool_rows_fn()],
            input_prompt="Enter tool name: ",
        )
        if not args.name:
            console.print("[yellow]No tool selected[/yellow]")
            return None
        info = guarded(tool_show_fn, args.name, host_name, context_name)
        render_kv_table(f"Tool: {args.name}", list(info.items()))
        return None
    if sub == "add":
        name = args.name
        if getattr(args, "interactive", False):
            name = pick_or_prompt_name(
                name, prompt_label="tool name", input_prompt="Enter tool name: "
            )
            if not name:
                console.print("[yellow]Tool add cancelled[/yellow]")
                return None
        result = local_operation(
            guarded,
            add_tool_fn,
            name,
            interactive=bool(getattr(args, "interactive", False)),
        )
        console.print(f"[green]Added tool[/green] {result['name']}")
        return None
    if sub == "edit":
        from dotcli.config_io import edit_yaml_config
        from dotcli.config_validation import validate_tools_config

        local_operation(
            edit_yaml_config,
            Path(tools_file_fn()),
            open_in_editor,
            validate_tools_config,
        )
        return None
    if sub == "remove":
        args.name = pick_or_prompt_name(
            args.name,
            prompt_label="tool",
            options=[str(row["name"]) for row in tool_rows_fn()],
            input_prompt="Enter tool name: ",
        )
        if not args.name:
            console.print("[yellow]No tool selected[/yellow]")
            return None
        result = local_operation(guarded, remove_tool_fn, args.name)
        console.print(f"[green]Removed tool[/green] {result['name']}")
        return None
    if sub in {"enable", "disable", "toggle"}:
        args.name = pick_or_prompt_name(
            args.name,
            prompt_label="tool",
            options=[str(row["name"]) for row in tool_rows_fn()],
            input_prompt="Enter tool name: ",
        )
        if not args.name:
            console.print("[yellow]No tool selected[/yellow]")
            return None
        declare_plan(("local", 2))
        result = local_unit(
            guarded,
            set_tool_enabled_fn,
            args.name,
            enabled=(sub == "enable") if sub != "toggle" else None,
            toggle=(sub == "toggle"),
            host=requested_host,
            context=requested_context,
        )
        local_unit(guarded, sync_tool_init_fn)
        console.print(f"[green]Updated tool[/green] {result['name']}")
        return None
    if sub in {"install", "uninstall", "update"}:
        args.name = pick_or_prompt_name(
            args.name,
            prompt_label="tool",
            options=[str(row["name"]) for row in tool_rows_fn()],
            input_prompt="Enter tool name: ",
        )
        if not args.name:
            console.print("[yellow]No tool selected[/yellow]")
            return None
        result = local_operation(guarded, run_tool_lifecycle_fn, args.name, sub)
        console.print(f"[green]Ran {sub}[/green] {result['name']}")
        return None
    if sub == "doctor":
        requested_name = getattr(args, "name", None)
        if requested_name:
            tool_names = (
                row.get("name", "")
                for row in guarded(tool_rows_fn, host_name, context_name)
            )
            require_known_resource_name(requested_name, tool_names, "Tool")
        rows = list(guarded(tool_doctor_fn, requested_name, host_name, context_name))
        render_tool_doctor(
            console, rows, host_name=host_name, context_name=context_name
        )
        return doctor_rows_exit_code(rows)
    if sub == "check":
        render_tool_availability(
            console,
            tool_rows_fn(host_name, context_name),
            host_name=host_name,
            context_name=context_name,
        )
        return None
    if sub == "sync-init":
        target = local_operation(guarded, sync_tool_init_fn)
        console.print(f"[green]Generated[/green] {target}")
        return None
    if sub == "checklist":
        names = list(getattr(args, "names", []) or [])
        if not names:
            rows = tool_rows_fn(host_name, context_name)
            options, mapping = checklist_options(rows, "name")
            names = [
                mapping[item]
                for item in run_fzf_multi(options, "Toggle tools (TAB to select): ")
                if item in mapping
            ]
        declare_plan(("local", len(names) + 1))
        for name in names:
            local_unit(
                set_tool_enabled_fn,
                name,
                toggle=True,
                host=requested_host,
                context=requested_context,
            )
        local_unit(sync_tool_init_fn)
        console.print(f"[green]Toggled tools[/green] count={len(names)}")
        return None
    parser.print_help()
    return None


def set_zsh_mode_and_render(
    mode: str,
    *,
    host_name: str,
    context_name: str,
    set_mode_fn,
    render_zsh_fn,
) -> dict[str, object]:
    """Commit mode + generated runtime as one rollback-capable operation."""
    with FilesystemTransaction(
        [Path(zsh_plugins_file())], collect_nested=True
    ) as transaction:
        result = set_mode_fn(mode)
        render_zsh_fn(host_name, dry_run=False, context=context_name)
        transaction.commit()
    return result


def handle_zsh_command(
    args: argparse.Namespace,
    *,
    console: Console,
    parser: argparse.ArgumentParser,
    resolve_runtime,
    render_table,
    render_kv_table,
    guarded,
    pick_or_prompt_name,
    run_fzf,
    run_fzf_multi,
    checklist_options,
    prompt_yes_no,
    prompt_input,
    open_in_editor,
    render_zsh_fn,
    zsh_doctor_fn,
    source_order_fn,
    zsh_files_fn,
    zsh_missing_fn,
    zsh_unused_fn,
    zsh_overrides_fn,
    zsh_phases_fn,
    zsh_why_fn,
    startup_trace_fn,
    source_rows_fn,
    set_source_order_fn,
    set_source_phase_fn,
    move_source_fn,
    normalize_sources_fn,
    startup_plan_fn,
    startup_why_fn,
    startup_doctor_fn,
    plugin_rows_fn,
    resolve_plugins_fn,
    add_plugin_fn,
    remove_plugin_fn,
    move_plugin_fn,
    set_plugin_enabled_fn,
    set_plugin_lazy_fn,
    set_plugin_lucid_fn,
    set_plugin_phase_fn,
    set_plugin_order_fn,
    set_plugins_enabled_by_pattern_fn,
    remove_plugins_by_pattern_fn,
    group_rows_fn,
    group_why_fn,
    add_group_fn,
    rename_group_fn,
    remove_group_fn,
    set_group_enabled_fn,
    set_group_order_fn,
    hook_status_fn,
    install_hook_fn,
    remove_hook_fn,
    zinit_blocks_fn,
    zinit_why_fn,
    completion_script_fn,
    completion_install_fn,
    completion_candidates_fn,
    completion_doctor_fn,
    tool_rows_fn,
    tool_show_fn,
    add_tool_fn,
    remove_tool_fn,
    set_tool_enabled_fn,
    sync_tool_init_fn,
    run_tool_lifecycle_fn,
    tool_doctor_fn,
    set_mode_fn,
    load_zsh_plugins_manifest_fn,
    load_tools_manifest_fn,
) -> int | None:
    requested_host = getattr(args, "host", None)
    requested_context = getattr(args, "context", None)
    runtime = resolve_runtime(requested_host, requested_context)
    host_name = runtime["host"]
    context_name = runtime["context"]
    if getattr(args, "zsh_command", None) == "render":
        render_kwargs = {
            "dry_run": getattr(args, "dry_run", False),
            "context": context_name,
        }
        outputs = (
            render_zsh_fn(host_name, **render_kwargs)
            if render_kwargs["dry_run"]
            else local_operation(render_zsh_fn, host_name, **render_kwargs)
        )
        if getattr(args, "dry_run", False) or getattr(args, "verbose", False):
            render_zsh_render_outputs(console, outputs)
        return
    elif getattr(args, "zsh_command", None) == "doctor":
        issues = list(guarded(zsh_doctor_fn, host_name, context_name))
        render_issue_list(console, issues, success_message="zsh/zinit checks passed")
        return doctor_issues_exit_code(issues)
    elif getattr(args, "zsh_command", None) == "source-order":
        render_table(
            f"Zsh Source Order ({host_name}:{context_name})",
            [
                {"header": "Phase", "key": "phase", "no_wrap": True},
                {"header": "Type", "key": "category", "no_wrap": True},
                {"header": "Name", "key": "logical_name", "style": "cyan"},
                {"header": "Group", "key": "group", "no_wrap": True},
            ],
            source_order_fn(host_name, context_name),
            narrow_headers={"Phase", "Type", "Name"},
        )
        return
    elif getattr(args, "zsh_command", None) == "files":
        render_table(
            f"Zsh Files ({host_name}:{context_name})",
            [
                {"header": "Phase", "key": "phase", "no_wrap": True},
                {"header": "Category", "key": "category", "no_wrap": True},
                {"header": "Name", "key": "logical_name", "style": "cyan"},
                {"header": "Target", "key": "target", "overflow": "ellipsis"},
                {
                    "header": "Exists",
                    "render": lambda row: "yes" if row["exists"] else "no",
                    "no_wrap": True,
                },
            ],
            zsh_files_fn(host_name, context_name),
            narrow_headers={"Phase", "Name", "Exists"},
        )
        return
    elif getattr(args, "zsh_command", None) == "missing":
        rows = zsh_missing_fn(host_name, context_name)
        if not rows:
            console.print("[green]No managed zsh targets are missing[/green]")
            return
        render_table(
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
        render_table(
            f"Zsh Unused ({host_name}:{context_name})",
            [
                {"header": "Kind", "key": "kind", "no_wrap": True},
                {"header": "Name", "key": "name", "style": "cyan"},
                {"header": "Phase", "key": "phase", "no_wrap": True},
                {"header": "Group", "key": "group", "no_wrap": True},
                {"header": "Reason", "key": "reason", "overflow": "fold"},
            ],
            zsh_unused_fn(host_name, context_name),
            narrow_headers={"Kind", "Name", "Reason"},
        )
        return
    elif getattr(args, "zsh_command", None) == "overrides":
        rows = zsh_overrides_fn(host_name, context_name)
        if not rows:
            console.print("[green]No host-specific overrides found[/green]")
            return
        render_table(
            f"Zsh Overrides ({host_name}:{context_name})",
            [
                {"header": "Name", "key": "logical_name", "style": "cyan"},
                {
                    "header": "Common Target",
                    "key": "common_target",
                    "overflow": "ellipsis",
                },
                {"header": "Host Target", "key": "host_target", "overflow": "ellipsis"},
            ],
            rows,
            narrow_headers={"Name", "Host Target"},
        )
        return
    elif getattr(args, "zsh_command", None) == "phases":
        render_table(
            f"Zsh Phases ({host_name}:{context_name})",
            [
                {"header": "Phase", "key": "phase", "no_wrap": True},
                {
                    "header": "Files",
                    "render": lambda row: row["files"],
                    "justify": "right",
                    "no_wrap": True,
                },
                {
                    "header": "Plugins",
                    "render": lambda row: row["plugins"],
                    "justify": "right",
                    "no_wrap": True,
                },
                {
                    "header": "Total",
                    "render": lambda row: row["total"],
                    "justify": "right",
                    "no_wrap": True,
                },
            ],
            zsh_phases_fn(host_name, context_name),
            narrow_headers={"Phase", "Total"},
        )
        return
    elif getattr(args, "zsh_command", None) == "why":
        info = zsh_why_fn(host_name, context_name, args.item)
        render_kv_table(f"Zsh Why ({host_name}:{context_name})", list(info.items()))
        return
    elif getattr(args, "zsh_command", None) == "trace":
        render_table(
            f"Zsh Trace ({host_name}:{context_name})",
            [
                {
                    "header": "#",
                    "render": lambda row: row["index"],
                    "justify": "right",
                    "no_wrap": True,
                },
                {"header": "Phase", "key": "phase", "no_wrap": True},
                {"header": "Type", "key": "category", "no_wrap": True},
                {"header": "Name", "key": "logical_name", "style": "cyan"},
                {"header": "Group", "key": "group", "no_wrap": True},
            ],
            startup_trace_fn(host_name, context_name),
            narrow_headers={"#", "Phase", "Name"},
        )
        return
    elif getattr(args, "zsh_command", None) == "sources":
        sub = getattr(args, "zsh_sources_command", None) or "list"
        if sub == "list":
            render_table(
                f"Zsh Sources ({host_name}:{context_name})",
                [
                    {
                        "header": "Phase",
                        "render": lambda row: row.get(
                            "phase_public", row.get("phase", "")
                        ),
                        "no_wrap": True,
                    },
                    {"header": "Category", "key": "category", "no_wrap": True},
                    {"header": "Name", "key": "logical_name", "style": "cyan"},
                    {
                        "header": "Order",
                        "render": lambda row: row.get("order", ""),
                        "justify": "right",
                        "no_wrap": True,
                    },
                ],
                source_rows_fn(host_name, context_name),
                narrow_headers={"Phase", "Name", "Order"},
            )
            return
        if sub == "why":
            info = zsh_why_fn(host_name, context_name, args.item)
            render_kv_table(
                f"Zsh Source Why ({host_name}:{context_name})", list(info.items())
            )
            return
        if sub == "order":
            result = local_operation(
                set_source_order_fn,
                args.item,
                args.order,
                scope_host=getattr(args, "scope_host", None),
            )
            render_action_result(
                console,
                "Updated source order",
                name=result["logical_name"],
                detail=f"-> {result['order']}",
            )
            return
        if sub == "phase":
            result = local_operation(
                set_source_phase_fn,
                args.item,
                args.phase,
                scope_host=getattr(args, "scope_host", None),
            )
            render_action_result(
                console,
                "Updated source phase",
                name=result["logical_name"],
                detail=f"-> {result['phase']}",
            )
            return
        if sub == "move":
            result = local_operation(
                move_source_fn,
                args.item,
                before=getattr(args, "before", None),
                after=getattr(args, "after", None),
                scope_host=getattr(args, "scope_host", None),
            )
            render_action_result(
                console,
                "Moved source",
                name=result["logical_name"],
                detail=f"-> {result['order']}",
            )
            return
        if sub == "normalize":
            changes = local_operation(
                normalize_sources_fn,
                write_filename_prefixes=getattr(args, "write_filename_prefixes", False),
            )
            render_action_result(
                console, "Normalized sources", detail=f"count={len(changes)}"
            )
            return
    elif getattr(args, "zsh_command", None) == "startup":
        sub = getattr(args, "zsh_startup_command", None) or "plan"
        if sub == "plan":
            render_table(
                f"Zsh Startup Plan ({host_name}:{context_name})",
                [
                    {
                        "header": "Phase",
                        "render": lambda row: row.get(
                            "phase_public", row.get("phase", "")
                        ),
                        "no_wrap": True,
                    },
                    {"header": "Type", "key": "category", "no_wrap": True},
                    {"header": "Name", "key": "logical_name", "style": "cyan"},
                    {"header": "Group", "key": "group", "no_wrap": True},
                    {
                        "header": "Order",
                        "render": lambda row: row.get("order", ""),
                        "justify": "right",
                        "no_wrap": True,
                    },
                ],
                startup_plan_fn(host_name, context_name),
                narrow_headers={"Phase", "Name", "Order"},
            )
            return
        if sub == "doctor":
            issues = list(guarded(startup_doctor_fn, host_name, context_name))
            render_issue_list(console, issues, success_message="startup checks passed")
            return doctor_issues_exit_code(issues)
        if sub == "trace":
            render_table(
                f"Zsh Startup Trace ({host_name}:{context_name})",
                [
                    {
                        "header": "#",
                        "render": lambda row: row["index"],
                        "justify": "right",
                        "no_wrap": True,
                    },
                    {"header": "Phase", "key": "phase", "no_wrap": True},
                    {"header": "Type", "key": "category", "no_wrap": True},
                    {"header": "Name", "key": "logical_name", "style": "cyan"},
                    {"header": "Group", "key": "group", "no_wrap": True},
                ],
                startup_trace_fn(host_name, context_name),
                narrow_headers={"#", "Phase", "Name"},
            )
            return
        if sub == "why":
            info = startup_why_fn(host_name, context_name, args.item)
            render_kv_table(
                f"Zsh Startup Why ({host_name}:{context_name})", list(info.items())
            )
            return
    elif getattr(args, "zsh_command", None) == "mode":
        sub = getattr(args, "zsh_mode_command", None) or "set"
        if sub == "set":
            result = local_operation(
                set_zsh_mode_and_render,
                args.mode,
                host_name=host_name,
                context_name=context_name,
                set_mode_fn=set_mode_fn,
                render_zsh_fn=render_zsh_fn,
            )
            render_action_result(console, "Set zsh plugin mode", name=result["mode"])
            return
    elif getattr(args, "zsh_command", None) == "hook":
        sub = getattr(args, "zsh_hook_command", None) or "status"
        if sub == "status":
            status = hook_status_fn()
            console.print(f"[cyan]{status['status']}[/cyan] {status['path']}")
            return
        if sub == "install":
            status = local_operation(
                install_hook_fn,
            )
            console.print(f"[green]{status['status']}[/green] {status['path']}")
            return
        if sub == "remove":
            status = local_operation(
                remove_hook_fn,
            )
            console.print(f"[green]{status['status']}[/green] {status['path']}")
            return
    elif getattr(args, "zsh_command", None) == "completion":
        sub = getattr(args, "zsh_completion_command", None) or "script"
        if sub == "script":
            console.print(completion_script_fn(), end="")
            return
        if sub == "install":
            status = local_operation(
                completion_install_fn,
            )
            console.print(f"[green]{status['status']}[/green] {status['path']}")
            return
        if sub == "candidates":
            for item in completion_candidates_fn(
                args.context,
                getattr(args, "query", None),
                host=getattr(args, "host", None),
                runtime_context=getattr(args, "runtime_context", None),
            ):
                console.print(item)
            return
        if sub == "doctor":
            if getattr(args, "context", None):
                issues = list(
                    guarded(
                        completion_doctor_fn,
                        getattr(args, "host", None) or host_name,
                        args.context,
                    )
                )
            else:
                issues = list(
                    guarded(
                        completion_doctor_fn,
                        getattr(args, "host", None) or host_name,
                    )
                )
            render_issue_list(
                console, issues, success_message="zsh completion checks passed"
            )
            return doctor_issues_exit_code(issues)
    elif getattr(args, "zsh_command", None) == "zinit":
        sub = getattr(args, "zsh_zinit_command", None) or "doctor"
        if sub == "doctor":
            issues = list(guarded(startup_doctor_fn, host_name, context_name))
            render_issue_list(console, issues, success_message="zinit checks passed")
            return doctor_issues_exit_code(issues)
        if sub == "order":
            render_zinit_order(
                console,
                plugin_rows_fn(host_name, context_name),
                host_name=host_name,
                context_name=context_name,
            )
            return
        if sub == "blocks":
            render_text_sections(
                console,
                [
                    (str(row["phase"]), str(row["content"]))
                    for row in zinit_blocks_fn(host_name, context_name)
                ],
            )
            return
        if sub == "why":
            info = zinit_why_fn(host_name, context_name, args.plugin)
            render_zinit_why(
                console, info, host_name=host_name, context_name=context_name
            )
            return
        if sub == "completions":
            render_zinit_completion_plugins(
                console,
                plugin_rows_fn(host_name, context_name),
                host_name=host_name,
                context_name=context_name,
            )
            return
    elif getattr(args, "zsh_command", None) == "plugins":
        sub = getattr(args, "zsh_plugins_command", None) or "list"
        if sub == "list":
            render_table(
                "Zsh Plugins",
                [
                    {"header": "Group", "key": "group", "no_wrap": True},
                    {
                        "header": "Plugin",
                        "render": lambda row: str(row.get("plugin", "")),
                        "style": "cyan",
                    },
                    {
                        "header": "Enabled",
                        "render": lambda row: (
                            "on" if row.get("enabled", True) else "off"
                        ),
                        "no_wrap": True,
                    },
                    {"header": "Phase", "key": "phase", "no_wrap": True},
                    {
                        "header": "Order",
                        "render": lambda row: row.get("order", ""),
                        "justify": "right",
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
                plugin_rows_fn(host_name, context_name),
                narrow_headers={"Plugin", "Enabled", "Phase", "Active"},
            )
            return
        elif sub in {"enable", "disable", "toggle"}:
            pattern = getattr(args, "pattern", None)
            if pattern:
                if sub == "toggle":
                    declare_plan(("local", 2))
                    results = local_unit(
                        set_plugins_enabled_by_pattern_fn,
                        pattern,
                        toggle=True,
                        group=getattr(args, "group", None),
                        host=requested_host,
                        context=requested_context,
                    )
                elif sub == "enable":
                    declare_plan(("local", 2))
                    results = local_unit(
                        set_plugins_enabled_by_pattern_fn,
                        pattern,
                        enabled=True,
                        group=getattr(args, "group", None),
                        host=requested_host,
                        context=requested_context,
                    )
                else:
                    declare_plan(("local", 2))
                    results = local_unit(
                        set_plugins_enabled_by_pattern_fn,
                        pattern,
                        enabled=False,
                        group=getattr(args, "group", None),
                        host=requested_host,
                        context=requested_context,
                    )
                local_unit(
                    render_zsh_fn, host_name, dry_run=False, context=context_name
                )
                render_action_result(
                    console,
                    "Updated plugins",
                    detail=f"pattern={pattern} count={len(results)}",
                )
                return
            if sub == "toggle":
                declare_plan(("local", 2))
                result = local_unit(
                    set_plugin_enabled_fn,
                    args.plugin,
                    toggle=True,
                    group=getattr(args, "group", None),
                    host=requested_host,
                    context=requested_context,
                )
            elif sub == "enable":
                declare_plan(("local", 2))
                result = local_unit(
                    set_plugin_enabled_fn,
                    args.plugin,
                    enabled=True,
                    group=getattr(args, "group", None),
                    host=requested_host,
                    context=requested_context,
                )
            else:
                declare_plan(("local", 2))
                result = local_unit(
                    set_plugin_enabled_fn,
                    args.plugin,
                    enabled=False,
                    group=getattr(args, "group", None),
                    host=requested_host,
                    context=requested_context,
                )
            local_unit(render_zsh_fn, host_name, dry_run=False, context=context_name)
            render_action_result(
                console,
                "Updated plugin",
                name=result["plugin"],
                detail=f"in group {result['group']}",
            )
            return
        elif sub == "add":
            if getattr(args, "interactive", False):
                if not getattr(args, "group", None):
                    selected_group = run_fzf(
                        [row["group"] for row in group_rows_fn()],
                        "Select target group: ",
                    )
                    if selected_group:
                        args.group = selected_group
                args.plugin = pick_or_prompt_name(
                    args.plugin,
                    prompt_label="plugin name",
                    input_prompt="Enter plugin name: ",
                )
                if not args.plugin:
                    console.print("[yellow]Plugin add cancelled[/yellow]")
                    return
            declare_plan(("local", 2))
            result = local_unit(
                add_plugin_fn,
                args.plugin,
                group=args.group,
                phase=getattr(args, "phase", None),
                host=requested_host,
                order=getattr(args, "order", None),
                before=getattr(args, "before", None),
                after=getattr(args, "after", None),
            )
            local_unit(render_zsh_fn, host_name, dry_run=False, context=context_name)
            render_action_result(
                console,
                "Added plugin",
                name=result["plugin"],
                detail=f"in group {result['group']}",
            )
            return
        elif sub == "checklist":
            names = list(getattr(args, "plugins", []) or [])
            if not names:
                rows = plugin_rows_fn(host_name, context_name)
                options, mapping = checklist_options(rows, "plugin")
                names = [
                    mapping[item]
                    for item in run_fzf_multi(
                        options, "Toggle plugins (TAB to select): "
                    )
                    if item in mapping
                ]
            updated = []
            if names:
                declare_plan(("local", len(names) + 1))
            for name in names:
                updated.append(
                    local_unit(
                        set_plugin_enabled_fn,
                        name,
                        toggle=True,
                        host=requested_host,
                        context=requested_context,
                    )
                )
            if updated:
                local_unit(
                    render_zsh_fn, host_name, dry_run=False, context=context_name
                )
                render_action_result(
                    console, "Toggled plugins", detail=f"count={len(updated)}"
                )
            else:
                console.print("[yellow]No plugins selected[/yellow]")
            return
        elif sub == "remove":
            pattern = getattr(args, "pattern", None)
            if pattern:
                declare_plan(("local", 2))
                removed = local_unit(
                    remove_plugins_by_pattern_fn,
                    pattern,
                    group=getattr(args, "group", None),
                )
                local_unit(
                    render_zsh_fn, host_name, dry_run=False, context=context_name
                )
                render_action_result(
                    console,
                    "Removed plugins",
                    detail=f"pattern={pattern} count={len(removed)}",
                )
                return
            declare_plan(("local", 2))
            result = local_unit(
                remove_plugin_fn,
                args.plugin,
                group=getattr(args, "group", None),
                host=requested_host,
                context=requested_context,
            )
            local_unit(render_zsh_fn, host_name, dry_run=False, context=context_name)
            render_action_result(
                console,
                "Removed plugin",
                name=result["plugin"],
                detail=f"from group {result['group']}",
            )
            return
        elif sub == "move":
            declare_plan(("local", 2))
            result = local_unit(
                move_plugin_fn,
                args.plugin,
                destination_group=getattr(args, "destination_group", None),
                source_group=getattr(args, "group", None),
                before=getattr(args, "before", None),
                after=getattr(args, "after", None),
            )
            local_unit(render_zsh_fn, host_name, dry_run=False, context=context_name)
            render_action_result(
                console,
                "Moved plugin",
                name=result["plugin"],
                detail=f"from {result['from_group']} to {result['to_group']}",
            )
            return
        elif sub == "order":
            declare_plan(("local", 2))
            result = local_unit(
                set_plugin_order_fn,
                args.plugin,
                args.order,
                group=getattr(args, "group", None),
            )
            local_unit(render_zsh_fn, host_name, dry_run=False, context=context_name)
            render_action_result(
                console,
                "Updated plugin order",
                name=result["plugin"],
                detail=f"-> {result['order']}",
            )
            return
        elif sub == "why":
            info = zinit_why_fn(host_name, context_name, args.plugin)
            render_kv_table(
                f"Plugin Why ({host_name}:{context_name})", list(info.items())
            )
            return
        elif sub == "lucid":
            declare_plan(("local", 2))
            result = local_unit(
                set_plugin_lucid_fn,
                args.plugin,
                args.state == "on",
                group=getattr(args, "group", None),
            )
            local_unit(render_zsh_fn, host_name, dry_run=False, context=context_name)
            render_action_result(
                console, "Updated plugin lucid flag", name=result["plugin"]
            )
            return
        elif sub == "lazy":
            declare_plan(("local", 2))
            result = local_unit(
                set_plugin_lazy_fn,
                args.plugin,
                args.wait,
                group=getattr(args, "group", None),
            )
            local_unit(render_zsh_fn, host_name, dry_run=False, context=context_name)
            render_action_result(
                console,
                "Updated plugin wait",
                name=result["plugin"],
                detail=f"-> {result['wait']}",
            )
            return
        elif sub == "phase":
            declare_plan(("local", 2))
            result = local_unit(
                set_plugin_phase_fn,
                args.plugin,
                args.phase,
                group=getattr(args, "group", None),
            )
            local_unit(render_zsh_fn, host_name, dry_run=False, context=context_name)
            render_action_result(
                console,
                "Updated plugin phase",
                name=result["plugin"],
                detail=f"-> {result['phase']}",
            )
            return
    elif getattr(args, "zsh_command", None) == "groups":
        sub = getattr(args, "zsh_groups_command", None) or "list"
        if sub == "list":
            render_table(
                "Zsh Plugin Groups",
                [
                    {"header": "Group", "key": "group", "style": "cyan"},
                    {
                        "header": "Enabled",
                        "render": lambda row: (
                            "on" if row.get("enabled", True) else "off"
                        ),
                        "no_wrap": True,
                    },
                    {"header": "Phase", "key": "phase", "no_wrap": True},
                    {
                        "header": "Order",
                        "render": lambda row: row.get("order", ""),
                        "justify": "right",
                        "no_wrap": True,
                    },
                    {
                        "header": "Plugins",
                        "render": lambda row: row.get("plugin_count", ""),
                        "justify": "right",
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
                group_rows_fn(host_name, context_name),
                narrow_headers={"Group", "Enabled", "Phase", "Active"},
            )
            return
        elif sub in {"enable", "disable", "toggle"}:
            if sub == "toggle":
                declare_plan(("local", 2))
                result = local_unit(
                    set_group_enabled_fn,
                    args.group,
                    toggle=True,
                    host=requested_host,
                    context=requested_context,
                )
            elif sub == "enable":
                declare_plan(("local", 2))
                result = local_unit(
                    set_group_enabled_fn,
                    args.group,
                    enabled=True,
                    host=requested_host,
                    context=requested_context,
                )
            else:
                declare_plan(("local", 2))
                result = local_unit(
                    set_group_enabled_fn,
                    args.group,
                    enabled=False,
                    host=requested_host,
                    context=requested_context,
                )
            local_unit(render_zsh_fn, host_name, dry_run=False, context=context_name)
            render_action_result(console, "Updated group", name=result["group"])
            return
        elif sub == "add":
            if getattr(args, "interactive", False):
                args.group = pick_or_prompt_name(
                    args.group,
                    prompt_label="group name",
                    input_prompt="Enter new group name: ",
                )
                if not args.group:
                    console.print("[yellow]Group add cancelled[/yellow]")
                    return
            declare_plan(("local", 2))
            result = local_unit(
                add_group_fn,
                args.group,
                phase=getattr(args, "phase", None),
                description=getattr(args, "description", None),
                order=getattr(args, "order", None),
            )
            local_unit(render_zsh_fn, host_name, dry_run=False, context=context_name)
            render_action_result(console, "Added group", name=result["group"])
            return
        elif sub == "checklist":
            names = list(getattr(args, "groups", []) or [])
            if not names:
                rows = group_rows_fn(host_name, context_name)
                options, mapping = checklist_options(rows, "group")
                names = [
                    mapping[item]
                    for item in run_fzf_multi(
                        options, "Toggle groups (TAB to select): "
                    )
                    if item in mapping
                ]
            updated = []
            if names:
                declare_plan(("local", len(names) + 1))
            for name in names:
                updated.append(
                    local_unit(
                        set_group_enabled_fn,
                        name,
                        toggle=True,
                        host=requested_host,
                        context=requested_context,
                    )
                )
            if updated:
                local_unit(
                    render_zsh_fn, host_name, dry_run=False, context=context_name
                )
                render_action_result(
                    console, "Toggled groups", detail=f"count={len(updated)}"
                )
            else:
                console.print("[yellow]No groups selected[/yellow]")
            return
        elif sub == "remove":
            declare_plan(("local", 2))
            result = local_unit(
                remove_group_fn,
                args.group,
                host=requested_host,
                context=requested_context,
            )
            local_unit(render_zsh_fn, host_name, dry_run=False, context=context_name)
            render_action_result(console, "Removed group", name=result["group"])
            return
        elif sub == "rename":
            declare_plan(("local", 2))
            result = local_unit(rename_group_fn, args.group, args.new_name)
            local_unit(render_zsh_fn, host_name, dry_run=False, context=context_name)
            render_action_result(
                console,
                "Renamed group",
                name=result["group"],
                detail=f"-> {result['new_group']}",
            )
            return
        elif sub == "order":
            declare_plan(("local", 2))
            result = local_unit(set_group_order_fn, args.group, args.order)
            local_unit(render_zsh_fn, host_name, dry_run=False, context=context_name)
            render_action_result(
                console,
                "Updated group order",
                name=result["group"],
                detail=f"-> {result['order']}",
            )
            return
        elif sub == "why":
            info = group_why_fn(host_name, context_name, args.group)
            render_kv_table(
                f"Group Why ({host_name}:{context_name})", list(info.items())
            )
            return

    parser.print_help()
    return


def handle_shell_asset_command(
    args: argparse.Namespace,
    *,
    command_name: str,
    console: Console,
    parser: argparse.ArgumentParser,
    resolve_runtime,
    row_fn,
    doctor_fn,
    inventory_fn,
    manifest_path_fn,
    shell_asset_names_fn,
    pick_or_prompt_name,
    guarded,
    show_shell_asset_fn,
    add_shell_asset_fn,
    open_in_editor,
    edit_shell_asset_entry_fn,
    render_zsh_fn,
    remove_shell_asset_fn,
    move_shell_asset_fn,
    rename_shell_asset_fn,
    set_shell_asset_enabled_fn,
    checklist_options,
    run_fzf_multi,
    run_fzf,
) -> int | None:
    runtime = resolve_runtime(
        getattr(args, "host", None), getattr(args, "context", None)
    )
    host_name = runtime["host"]
    context_name = runtime["context"]
    sub = getattr(args, f"{command_name}_command", None) or "list"
    if sub == "list":
        rows = row_fn(host_name, context_name)
        render_shell_asset_rows(
            console, command_name, rows, host_name=host_name, context_name=context_name
        )
        return 0
    if sub == "show":
        args.name = pick_or_prompt_name(
            getattr(args, "name", None),
            prompt_label=f"{command_name}",
            options=shell_asset_names_fn(command_name),
            input_prompt=f"Enter {command_name} name: ",
        )
        if not args.name:
            print_cancelled(console, f"No {command_name} selected")
            return 0
        info = guarded(show_shell_asset_fn, command_name, args.name)
        entry = info["entry"]
        if command_name == "env" and entry.get("secret_ref"):
            entry = dict(entry)
            entry.pop("value", None)
        render_shell_asset_details(console, command_name, args.name, entry)
        return 0
    if sub == "add":
        args.name = pick_or_prompt_name(
            getattr(args, "name", None),
            prompt_label=f"{command_name} name",
            input_prompt=f"Enter {command_name} name: ",
        )
        if not args.name:
            print_cancelled(console, f"{command_name.title()} add cancelled")
            return 0
        if getattr(args, "scope", "common") == "host" and not getattr(
            args, "host", None
        ):
            args.host = host_name
        if command_name == "env":
            from dotcli.shell_assets import _secret_like

            if _secret_like(args.name) and not getattr(args, "secret", False):
                raise ValueError("Secret-like environment values require --secret.")
            if getattr(args, "secret", False):
                import getpass
                import sys

                if getattr(args, "value", ""):
                    raise ValueError(
                        "Do not pass secret values through command arguments."
                    )
                if not sys.stdin.isatty() or not sys.stderr.isatty():
                    raise ValueError(
                        "Secret creation requires a private interactive prompt."
                    )
                args.value = getpass.getpass("Secret value: ")
                if args.value != getpass.getpass("Confirm secret value: "):
                    raise ValueError("Secret value confirmation differs.")
        if (
            command_name in {"alias", "env"}
            and not getattr(args, "value", "")
            and not getattr(args, "secret", False)
        ):
            args.value = input(f"Enter {command_name} value: ").strip()
        if command_name == "function" and not getattr(args, "body", ""):
            args.body = input("Enter function body (single line starter): ").strip()
        declare_plan(("local", 2 if getattr(args, "secret", False) else 3))
        result = local_unit(
            guarded,
            add_shell_asset_fn,
            command_name,
            args.name,
            value=getattr(args, "value", ""),
            body=getattr(args, "body", ""),
            scope=getattr(args, "scope", "common"),
            host=(
                host_name
                if getattr(args, "scope", "common") == "host"
                else getattr(args, "host", None)
            ),
            description=getattr(args, "description", ""),
            tags=list(getattr(args, "tags", []) or []),
            contexts=list(getattr(args, "contexts", []) or []),
            secret=bool(getattr(args, "secret", False)),
            secret_ref=getattr(args, "secret_ref", None),
        )
        if not getattr(args, "secret", False):
            local_unit(edit_shell_asset_entry_fn, command_name, result["key"])
        local_unit(render_zsh_fn, host_name, dry_run=False, context=context_name)
        render_action_result(console, f"Added {command_name}", name=result["name"])
        return 0
    if sub == "edit":
        selected_name = pick_or_prompt_name(
            getattr(args, "name", None),
            prompt_label=f"{command_name}",
            options=shell_asset_names_fn(command_name),
            input_prompt=f"Enter {command_name} name: ",
        )
        if selected_name:
            declare_plan(("local", 2))
            result = local_unit(
                guarded, edit_shell_asset_entry_fn, command_name, selected_name
            )
            local_unit(render_zsh_fn, host_name, dry_run=False, context=context_name)
            render_action_result(
                console, f"Updated {command_name}", name=result["name"]
            )
        else:
            if command_name == "env":
                raise ValueError(
                    "Raw environment manifest editing is disabled; select an entry."
                )
            from dotcli.config_io import edit_yaml_config
            from dotcli.config_validation import (
                validate_aliases_config,
                validate_functions_config,
            )

            validator = {
                "alias": validate_aliases_config,
                "function": validate_functions_config,
            }[command_name]
            local_operation(
                edit_yaml_config,
                manifest_path_fn(command_name),
                open_in_editor,
                validator,
            )
        return 0
    if sub == "remove":
        args.name = pick_or_prompt_name(
            getattr(args, "name", None),
            prompt_label=f"{command_name}",
            options=shell_asset_names_fn(command_name),
            input_prompt=f"Enter {command_name} name: ",
        )
        if not args.name:
            print_cancelled(console, f"No {command_name} selected")
            return 0
        declare_plan(("local", 2))
        result = local_unit(guarded, remove_shell_asset_fn, command_name, args.name)
        local_unit(render_zsh_fn, host_name, dry_run=False, context=context_name)
        render_action_result(console, f"Removed {command_name}", name=result["name"])
        return 0
    if sub == "move":
        args.name = pick_or_prompt_name(
            getattr(args, "name", None),
            prompt_label=f"{command_name}",
            options=shell_asset_names_fn(command_name),
            input_prompt=f"Enter {command_name} name: ",
        )
        if not args.name:
            print_cancelled(console, f"No {command_name} selected")
            return 0
        if not getattr(args, "to", None):
            args.to = run_fzf(
                ["common", "pc-common", "host"], f"Move {command_name} to scope: "
            )
        if not args.to:
            print_cancelled(console, f"{command_name.title()} move cancelled")
            return 0
        declare_plan(("local", 2))
        result = local_unit(
            guarded,
            move_shell_asset_fn,
            command_name,
            args.name,
            scope=args.to,
            host=host_name if args.to == "host" else getattr(args, "host", None),
        )
        local_unit(render_zsh_fn, host_name, dry_run=False, context=context_name)
        render_action_result(console, f"Moved {command_name}", name=result["name"])
        return 0
    if sub == "rename":
        args.name = pick_or_prompt_name(
            getattr(args, "name", None),
            prompt_label=f"{command_name}",
            options=shell_asset_names_fn(command_name),
            input_prompt=f"Enter {command_name} name: ",
        )
        if not args.name:
            print_cancelled(console, f"No {command_name} selected")
            return 0
        if not getattr(args, "new_name", None):
            args.new_name = input(f"Enter new {command_name} name: ").strip()
        if not args.new_name:
            print_cancelled(console, f"{command_name.title()} rename cancelled")
            return 0
        declare_plan(("local", 2))
        result = local_unit(
            guarded, rename_shell_asset_fn, command_name, args.name, args.new_name
        )
        local_unit(render_zsh_fn, host_name, dry_run=False, context=context_name)
        render_action_result(
            console,
            f"Renamed {command_name}",
            name=args.name,
            detail=f"-> {result['name']}",
        )
        return 0
    if sub in {"enable", "disable", "toggle"}:
        args.name = pick_or_prompt_name(
            getattr(args, "name", None),
            prompt_label=f"{command_name}",
            options=shell_asset_names_fn(command_name),
            input_prompt=f"Enter {command_name} name: ",
        )
        if not args.name:
            print_cancelled(console, f"No {command_name} selected")
            return 0
        declare_plan(("local", 2))
        result = local_unit(
            guarded,
            set_shell_asset_enabled_fn,
            command_name,
            args.name,
            enabled=(sub == "enable") if sub != "toggle" else None,
            toggle=(sub == "toggle"),
        )
        local_unit(render_zsh_fn, host_name, dry_run=False, context=context_name)
        render_action_result(
            console,
            f"Updated {command_name}",
            name=result["name"],
            detail=f"enabled={result['enabled']}",
        )
        return 0
    if sub == "doctor":
        rows = list(guarded(doctor_fn, host_name, context_name))
        render_shell_asset_doctor(
            console, command_name, rows, host_name=host_name, context_name=context_name
        )
        return doctor_rows_exit_code(rows)
    if sub == "inventory":
        rows = inventory_fn()
        render_shell_asset_inventory(console, command_name, rows)
        return 0
    if sub == "checklist":
        names = list(getattr(args, "names", []) or [])
        if not names:
            rows = row_fn(host_name, context_name)
            options, mapping = checklist_options(rows, "name")
            names = [
                mapping[item]
                for item in run_fzf_multi(
                    options, f"Toggle {command_name}s (TAB to select): "
                )
                if item in mapping
            ]
        declare_plan(("local", len(names) + 1))
        for name in names:
            local_unit(set_shell_asset_enabled_fn, command_name, name, toggle=True)
        local_unit(render_zsh_fn, host_name, dry_run=False, context=context_name)
        render_action_result(
            console, f"Toggled {command_name}s", detail=f"count={len(names)}"
        )
        return 0
    parser.print_help()
    return 0


def handle_web_command(args: argparse.Namespace, *, run_web_server_fn) -> int | None:
    return run_web_server_fn(
        host=str(getattr(args, "host", "127.0.0.1")),
        port=int(getattr(args, "port", 8080)),
        reload=bool(getattr(args, "reload", False)),
    )
