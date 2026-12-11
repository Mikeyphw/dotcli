from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass

from dotcli.completion_kinds import COMPLETION_KINDS
from dotcli.invariants import HOST_KIND_VALUES, WAKE_METHOD_VALUES
from dotcli.version import get_version


class RichArgumentParser(argparse.ArgumentParser):
    def add_subparsers(self, **kwargs):
        kwargs.setdefault("parser_class", type(self))
        return super().add_subparsers(**kwargs)

    def _should_use_plain_help(self, file=None) -> bool:
        return bool(__import__("os").environ.get("TERMUX_VERSION"))

    @staticmethod
    def _visible(action) -> bool:
        return action.help is not argparse.SUPPRESS

    def _iter_positionals(self):
        for action in self._actions:
            if isinstance(action, argparse._HelpAction):
                continue
            if isinstance(action, argparse._SubParsersAction):
                continue
            if action.option_strings or not self._visible(action):
                continue
            yield action

    def _iter_options(self):
        for action in self._actions:
            if isinstance(action, argparse._HelpAction):
                continue
            if isinstance(action, argparse._SubParsersAction):
                continue
            if not action.option_strings or not self._visible(action):
                continue
            yield action

    def _iter_subcommands(self):
        for action in self._actions:
            if isinstance(action, argparse._SubParsersAction):
                for subaction in action._get_subactions():
                    if self._visible(subaction):
                        yield subaction

    def _action_invocation(self, action) -> str:
        # Delegate option formatting to argparse instead of maintaining a
        # second CLI grammar in the Rich presenter. Positional usage still
        # needs explicit nargs handling because argparse only includes optional
        # brackets in the full usage formatter, not in action invocations.
        if action.option_strings:
            formatter = self._get_formatter()
            # Python 3.14 argparse can color individual tokens. The custom
            # presenter assembles and pads semantic text, so use a plain
            # formatter here without changing parser or process color policy.
            set_color = getattr(formatter, "_set_color", None)
            if callable(set_color):
                set_color(False)
            return formatter._format_action_invocation(action)
        return self._positional_invocation(action)

    def _positional_invocation(self, action) -> str:
        choices = getattr(action, "choices", None)
        if choices:
            base = "{" + ",".join(str(choice) for choice in choices) + "}"
        else:
            base = str(action.metavar or action.dest).upper()
        nargs = getattr(action, "nargs", None)
        if nargs is None:
            return base
        if nargs == "?":
            return f"[{base}]"
        if nargs == "*":
            return f"[{base} ...]"
        if nargs == "+":
            return f"{base} [{base} ...]"
        if isinstance(nargs, int):
            return " ".join(base for _ in range(nargs))
        return base

    def print_help(self, file=None):
        if self._should_use_plain_help(file=file):
            return super().print_help(file=file)

        stream = file or sys.stdout
        usage_parts = [self.prog]
        for action in self._iter_options():
            invocation = self._action_invocation(action)
            usage_parts.append(invocation if action.required else f"[{invocation}]")
        for action in self._iter_positionals():
            usage_parts.append(self._action_invocation(action))
        subcommands = list(self._iter_subcommands())
        if subcommands:
            choices = ",".join(action.dest for action in subcommands)
            usage_parts.append(f"{{{choices}}} ...")
        lines = ["Usage: " + " ".join(usage_parts)]
        if self.description:
            lines.extend(["", self.description])

        positionals = list(self._iter_positionals())
        if positionals:
            lines.extend(["", "Arguments"])
            for action in positionals:
                invocation = self._action_invocation(action)
                lines.append(f"  {invocation:<28} {action.help or ''}".rstrip())

        options = list(self._iter_options())
        if options:
            lines.extend(["", "Options"])
            for action in options:
                invocation = self._action_invocation(action)
                lines.append(f"  {invocation:<28} {action.help or ''}".rstrip())

        if subcommands:
            lines.extend(["", "Subcommands"])
            for action in subcommands:
                lines.append(f"  {action.dest:<28} {action.help or ''}".rstrip())

        stream.write("\n".join(lines) + "\n")


@dataclass(frozen=True)
class ParserBundle:
    parser: argparse.ArgumentParser
    host_parser: argparse.ArgumentParser
    symlinks_parser: argparse.ArgumentParser
    rsync_parser: argparse.ArgumentParser
    git_parser: argparse.ArgumentParser
    completion_parser: argparse.ArgumentParser
    bin_parser: argparse.ArgumentParser
    tool_parser: argparse.ArgumentParser
    zsh_parser: argparse.ArgumentParser
    alias_parser: argparse.ArgumentParser
    env_parser: argparse.ArgumentParser
    function_parser: argparse.ArgumentParser


def build_parser() -> ParserBundle:
    parser = RichArgumentParser(description="Dotfile Build System CLI")
    parser.add_argument(
        "--version", action="version", version=f"dotcli {get_version()}"
    )
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    for command, description in (
        ("plan", "Inspect the configured local deployment and its preconditions"),
        ("diff", "Show deployment changes and conflicts without applying them"),
    ):
        preview = subparsers.add_parser(command, help=description)
        preview.add_argument("--host")
        preview.add_argument("--context")
        preview.add_argument(
            "--force",
            action="store_true",
            help="Preview native backup-and-replace policy; never apply",
        )

    verify = subparsers.add_parser(
        "verify", help="Verify the selected local deployment without writing"
    )
    verify.add_argument("--host")
    verify.add_argument("--context")

    reconcile = subparsers.add_parser(
        "reconcile", help="Reconcile a fresh local deployment plan transactionally"
    )
    reconcile.add_argument("--host")
    reconcile.add_argument("--context")
    reconcile.add_argument(
        "--force",
        action="store_true",
        help="Back up unmanaged destinations before replacement",
    )
    reconcile.add_argument(
        "--yes", action="store_true", help="Approve native local reconciliation"
    )

    transactions = subparsers.add_parser(
        "transaction", help="Inspect and recover interrupted filesystem transactions"
    )
    transaction_commands = transactions.add_subparsers(
        dest="transaction_command", required=True
    )
    transaction_commands.add_parser("list", help="List transaction journal status")
    recover = transaction_commands.add_parser(
        "recover", help="Resume rollback of an interrupted transaction"
    )
    recover.add_argument("id", help="Exact transaction ID")
    recover.add_argument(
        "--yes",
        action="store_true",
        required=True,
        help="Approve rollback of the recorded mutation scope",
    )

    execution = subparsers.add_parser(
        "execution",
        help="Inspect shared live-operation admission and reconcile stopped operations",
    )
    execution_commands = execution.add_subparsers(
        dest="execution_command", required=True
    )
    execution_commands.add_parser(
        "status", help="Inspect the current execution reservation"
    )
    history = execution_commands.add_parser(
        "history", help="List durable CLI and Web live-operation metadata"
    )
    history.add_argument("--limit", type=int, default=20)
    history.add_argument(
        "--legacy",
        action="store_true",
        help="Inspect preserved unassigned pre-M17 history (read-only)",
    )
    for action, help_text in (
        ("receipt", "Inspect a shared execution receipt"),
        ("cancel", "Request cancellation of a live operation"),
    ):
        command = execution_commands.add_parser(action, help=help_text)
        command.add_argument("id", help="Exact execution reservation ID")
        if action == "receipt":
            command.add_argument(
                "--legacy", action="store_true", help="Inspect an exact pre-M17 receipt"
            )
    reconcile = execution_commands.add_parser(
        "reconcile", help="Acknowledge externally inspected stopped operation"
    )
    reconcile.add_argument("id", help="Exact execution reservation ID")
    reconcile.add_argument(
        "--yes",
        action="store_true",
        required=True,
        help="Confirm effects inspected and filesystem recovery completed",
    )

    # Host-info subcommand
    subparsers.add_parser(
        "host-info",
        help="Show current hostname, host folder, and metadata from hosts.yaml",
    )
    host_parser = subparsers.add_parser(
        "host", help="Manage host registrations and scaffolds"
    )
    host_subparsers = host_parser.add_subparsers(
        dest="host_command", help="Host commands"
    )
    host_subparsers.add_parser("list", help="List registered hosts")

    host_show_parser = host_subparsers.add_parser("show", help="Show host metadata")
    host_show_parser.add_argument(
        "host", nargs="?", help="Host to inspect (default: current host)"
    )

    host_add_parser = host_subparsers.add_parser(
        "add", help="Register a host and create the standard scaffold"
    )
    host_add_parser.add_argument("host", help="Host name to register")
    host_add_parser.add_argument("--user", required=True, help="Remote username")
    host_add_parser.add_argument("--ip", required=True, help="Host IP address")
    host_add_parser.add_argument("--home", required=True, help="Remote home directory")
    host_add_parser.add_argument("--port", type=int, default=22, help="SSH port")
    host_add_parser.add_argument(
        "--kind", choices=tuple(sorted(HOST_KIND_VALUES)), help="Optional host kind"
    )
    host_add_parser.add_argument(
        "--ssh-host", dest="ssh_host", help="Optional SSH host override"
    )
    host_add_parser.add_argument(
        "--chroot-path", dest="chroot_path", help="Optional chroot path"
    )
    host_add_parser.add_argument(
        "--wake-method",
        dest="wake_method",
        choices=tuple(sorted(WAKE_METHOD_VALUES)),
        help="Optional wake method",
    )
    host_add_parser.add_argument(
        "--wake-port", dest="wake_port", type=int, help="Optional wake port"
    )
    host_add_parser.add_argument(
        "--disabled", action="store_true", help="Register the host as disabled"
    )
    host_add_parser.add_argument(
        "--update",
        action="store_true",
        help="Update an existing host instead of failing",
    )
    host_add_parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite scaffold files when they already exist",
    )
    host_add_parser.add_argument(
        "-d",
        "--dry-run",
        action="store_true",
        help="Print what would change without writing",
    )
    host_add_parser.add_argument(
        "-v", "--verbose", action="store_true", help="Verbose output"
    )

    host_remove_parser = host_subparsers.add_parser(
        "remove", help="Remove a host registration"
    )
    host_remove_parser.add_argument("host", help="Host name to remove")
    host_remove_parser.add_argument(
        "-d",
        "--dry-run",
        action="store_true",
        help="Print what would change without writing",
    )
    host_remove_parser.add_argument(
        "--if-exists",
        "--ignore-missing",
        dest="if_exists",
        action="store_true",
        help="Treat an already-missing host as a successful no-op",
    )

    host_edit_parser = host_subparsers.add_parser(
        "edit", help="Open hosts.yaml in $EDITOR"
    )
    host_edit_parser.add_argument(
        "host", nargs="?", help="Optional host name to validate before opening"
    )

    prune_parser = subparsers.add_parser(
        "prune", help="Delete *.bak migration/backup files under DOTFILES"
    )
    prune_parser.add_argument(
        "dotfiles_dir",
        nargs="?",
        help="Dotfiles directory to prune (default: DOTFILES)",
    )
    prune_parser.add_argument(
        "-v", "--verbose", action="store_true", help="Verbose output"
    )
    prune_parser.add_argument(
        "-q", "--quiet", action="store_true", help="No output at all"
    )

    config_parser = subparsers.add_parser(
        "config", help="Manage dotcli configuration files"
    )
    config_subparsers = config_parser.add_subparsers(
        dest="config_command", help="Config commands"
    )
    from dotcli.config_schemas import SCHEMA_KINDS

    for command, description in (
        ("schema", "Describe supported versioned configuration schemas"),
        ("validate", "Validate active configuration without migration or writes"),
    ):
        command_parser = config_subparsers.add_parser(command, help=description)
        command_parser.add_argument("kind", nargs="?", choices=SCHEMA_KINDS)
        command_parser.add_argument("--schema-version", type=int, default=1)

    effective_parser = config_subparsers.add_parser(
        "effective", help="Inspect effective runtime configuration without writes"
    )
    effective_parser.add_argument("--host")
    effective_parser.add_argument("--context")

    desired_parser = config_subparsers.add_parser(
        "desired", help="Compile canonical desired state without live probes or writes"
    )
    desired_parser.add_argument("--host")
    desired_parser.add_argument("--context")

    split_parser = config_subparsers.add_parser(
        "split-dotclirc", help="Split dotclirc.yaml into canonical fragments"
    )
    split_parser.add_argument(
        "--force", action="store_true", help="Overwrite existing fragments"
    )

    bin_parser = subparsers.add_parser(
        "bin", help="Manage repo-tracked binaries and scripts"
    )
    bin_subparsers = bin_parser.add_subparsers(
        dest="bin_command", help="Binary commands"
    )

    bin_list_parser = bin_subparsers.add_parser("list", help="List managed binaries")
    bin_list_parser.add_argument(
        "--detailed", action="store_true", help="Show detailed binary metadata"
    )
    bin_list_parser.add_argument(
        "--scope", choices=("common", "host"), help="Filter by scope"
    )
    bin_list_parser.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Filter host-scoped entries by host (default: current host)",
    )
    bin_list_parser.add_argument(
        "--unmanaged",
        action="store_true",
        help="Include unmanaged bin assets in the output",
    )
    bin_list_parser.add_argument(
        "--include-completion-assets",
        action="store_true",
        help="Include completion-only managed assets",
    )

    bin_show_parser = bin_subparsers.add_parser(
        "show", help="Show a managed binary entry"
    )
    bin_show_parser.add_argument("name", nargs="?", help="Binary name")

    bin_add_parser = bin_subparsers.add_parser("add", help="Add a managed binary entry")
    bin_add_parser.add_argument("name", nargs="?", help="Binary name")
    bin_add_parser.add_argument(
        "--scope", choices=("common", "host"), default="common", help="Binary scope"
    )
    bin_add_parser.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Host when using host scope (default: current host)",
    )
    bin_add_parser.add_argument(
        "--description", default="", help="Optional description"
    )
    bin_add_parser.add_argument(
        "--kind",
        choices=("script", "binary", "wrapper", "symlink"),
        default="script",
        help="Binary kind",
    )
    bin_add_parser.add_argument("--interpreter", help="Interpreter hint")
    bin_add_parser.add_argument(
        "--with-completion",
        action="store_true",
        dest="with_completion",
        help="Create a paired completion asset and open it after the binary",
    )
    bin_add_parser.add_argument(
        "--completion-kind",
        choices=COMPLETION_KINDS,
        default="zsh",
        help="Completion script kind",
    )
    bin_add_parser.add_argument(
        "--generated-by", help="Shell command that emits the completion script"
    )
    bin_add_parser.add_argument("--tags", nargs="*", default=[], help="Optional tags")
    bin_add_parser.add_argument(
        "--interactive",
        action="store_true",
        help="Prompt for binary details interactively; required when omitting name",
    )

    bin_import_parser = bin_subparsers.add_parser(
        "import", help="Adopt an existing bin file into the manifest"
    )
    bin_import_parser.add_argument("path", help="Path to a file under dotfiles/*/bin")
    bin_import_parser.add_argument("--name", help="Optional manifest name override")
    bin_import_parser.add_argument(
        "--description", default="", help="Optional description"
    )
    bin_import_parser.add_argument(
        "--tags", nargs="*", default=[], help="Optional tags"
    )

    bin_edit_parser = bin_subparsers.add_parser(
        "edit", help="Open the managed binary in $EDITOR"
    )
    bin_edit_parser.add_argument("name", help="Binary name")
    bin_edit_parser.add_argument(
        "--completion", action="store_true", help="Also open the paired completion file"
    )

    bin_remove_parser = bin_subparsers.add_parser(
        "remove", help="Remove a managed binary"
    )
    bin_remove_parser.add_argument("name", nargs="?", help="Binary name")

    bin_move_parser = bin_subparsers.add_parser(
        "move", help="Move a binary between common and host scope"
    )
    bin_move_parser.add_argument("name", nargs="?", help="Binary name")
    bin_move_parser.add_argument(
        "--to", choices=("common", "host"), help="Destination scope"
    )
    bin_move_parser.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Destination host when moving to host scope (default: current host)",
    )

    bin_rename_parser = bin_subparsers.add_parser(
        "rename", help="Rename a managed binary"
    )
    bin_rename_parser.add_argument("name", nargs="?", help="Current binary name")
    bin_rename_parser.add_argument("new_name", nargs="?", help="New binary name")

    for command_name in ("enable", "disable", "toggle", "backup", "restore"):
        parser_item = bin_subparsers.add_parser(
            command_name, help=f"{command_name.replace('-', ' ').title()} a binary"
        )
        parser_item.add_argument("name", nargs="?", help="Binary name")

    bin_doctor_parser = bin_subparsers.add_parser(
        "doctor", help="Diagnose managed binaries"
    )
    bin_doctor_parser.add_argument("name", nargs="?", help="Optional binary name")

    bin_inventory_parser = bin_subparsers.add_parser(
        "inventory", help="Scan managed and unmanaged bin assets"
    )
    bin_inventory_parser.add_argument(
        "--scope", choices=("common", "host"), help="Filter by scope"
    )
    bin_inventory_parser.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Filter host-scoped entries by host (default: current host)",
    )

    bin_orphaned_parser = bin_subparsers.add_parser(
        "orphaned", help="Show orphaned completion files"
    )
    bin_orphaned_parser.add_argument(
        "--scope", choices=("common", "host"), help="Filter by scope"
    )
    bin_orphaned_parser.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Filter host-scoped entries by host (default: current host)",
    )

    bin_subparsers.add_parser(
        "shadow-map", help="Show common-vs-host command shadowing"
    )

    bin_checklist_parser = bin_subparsers.add_parser(
        "checklist", help="Toggle multiple binaries from an fzf checklist"
    )
    bin_checklist_parser.add_argument(
        "names", nargs="*", help="Optional binary names to toggle directly"
    )
    bin_checklist_parser.add_argument(
        "--include-completion-assets",
        action="store_true",
        help="Include completion-only managed assets",
    )

    def _add_shell_asset_parsers(command_name: str, help_text: str):
        parser = subparsers.add_parser(command_name, help=help_text)
        sub = parser.add_subparsers(
            dest=f"{command_name}_command", help=f"{command_name.title()} commands"
        )
        list_parser = sub.add_parser(
            "list", help=f"List managed {command_name} entries"
        )
        list_parser.add_argument(
            "-H",
            "--for-host",
            dest="host",
            help="Specific host to inspect (default: current host)",
        )
        list_parser.add_argument(
            "-C",
            "--context",
            help="Specific shell context to inspect (default: current context)",
        )
        show_parser = sub.add_parser(
            "show", help=f"Show a managed {command_name} entry"
        )
        show_parser.add_argument("name", nargs="?", help=f"{command_name.title()} name")
        add_parser = sub.add_parser("add", help=f"Add a managed {command_name} entry")
        add_parser.add_argument("name", nargs="?", help=f"{command_name.title()} name")
        add_parser.add_argument(
            "--value", default="", help="Value for alias/env entries"
        )
        add_parser.add_argument("--body", default="", help="Body for function entries")
        add_parser.add_argument(
            "--scope",
            choices=("common", "pc-common", "host"),
            default="common",
            help="Entry scope",
        )
        add_parser.add_argument(
            "-H",
            "--for-host",
            dest="host",
            help="Host when using host scope (default: current host)",
        )
        add_parser.add_argument(
            "-C",
            "--context",
            dest="contexts",
            action="append",
            help="Restrict entry to one or more shell contexts",
        )
        add_parser.add_argument(
            "--description", default="", help="Optional description"
        )
        add_parser.add_argument("--tags", nargs="*", default=[], help="Optional tags")
        if command_name == "env":
            add_parser.add_argument(
                "--secret",
                action="store_true",
                help="Store the value in the encrypted secret registry",
            )
            add_parser.add_argument(
                "--secret-ref", help="Explicit secret reference key"
            )
        if command_name == "env":
            storage = sub.add_parser(
                "secrets", help="Inspect or update encrypted secret storage"
            )
            commands = storage.add_subparsers(
                dest="secret_storage_command", required=True
            )
            for action in ("status", "verify", "migrate", "rotate", "contain"):
                command = commands.add_parser(action)
                if action in {"migrate", "rotate", "contain"}:
                    command.add_argument(
                        "--yes",
                        action="store_true",
                        required=True,
                        help="Approve atomic encrypted-store replacement",
                    )
        edit_parser = sub.add_parser(
            "edit", help=f"Edit a managed {command_name} entry or open the manifest"
        )
        edit_parser.add_argument(
            "name", nargs="?", help=f"Optional {command_name.title()} name"
        )
        remove_parser = sub.add_parser(
            "remove", help=f"Remove a managed {command_name} entry"
        )
        remove_parser.add_argument(
            "name", nargs="?", help=f"{command_name.title()} name"
        )
        move_parser = sub.add_parser(
            "move", help=f"Move a managed {command_name} entry between scopes"
        )
        move_parser.add_argument("name", nargs="?", help=f"{command_name.title()} name")
        move_parser.add_argument(
            "--to", choices=("common", "pc-common", "host"), help="Destination scope"
        )
        move_parser.add_argument(
            "-H",
            "--for-host",
            dest="host",
            help="Destination host when moving to host scope (default: current host)",
        )
        rename_parser = sub.add_parser(
            "rename", help=f"Rename a managed {command_name} entry"
        )
        rename_parser.add_argument(
            "name", nargs="?", help=f"Current {command_name} name"
        )
        rename_parser.add_argument("new_name", nargs="?", help="New name")
        for action_name in ("enable", "disable", "toggle"):
            action_parser = sub.add_parser(
                action_name,
                help=f"{action_name.title()} a managed {command_name} entry",
            )
            action_parser.add_argument(
                "name", nargs="?", help=f"{command_name.title()} name"
            )
        doctor_parser = sub.add_parser(
            "doctor", help=f"Diagnose managed {command_name} entries"
        )
        doctor_parser.add_argument(
            "-H",
            "--for-host",
            dest="host",
            help="Specific host to inspect (default: current host)",
        )
        doctor_parser.add_argument(
            "-C",
            "--context",
            help="Specific shell context to inspect (default: current context)",
        )
        sub.add_parser(
            "inventory", help=f"Show unmanaged leftover {command_name} blocks"
        )
        checklist_parser = sub.add_parser(
            "checklist",
            help=f"Toggle multiple {command_name} entries from an fzf checklist",
        )
        checklist_parser.add_argument(
            "names", nargs="*", help=f"Optional {command_name} names to toggle directly"
        )
        checklist_parser.add_argument(
            "-H",
            "--for-host",
            dest="host",
            help="Specific host to inspect (default: current host)",
        )
        checklist_parser.add_argument(
            "-C",
            "--context",
            help="Specific shell context to inspect (default: current context)",
        )
        return parser

    alias_parser = _add_shell_asset_parsers("alias", "Manage shell aliases")
    env_parser = _add_shell_asset_parsers("env", "Manage shell environment variables")
    function_parser = _add_shell_asset_parsers("function", "Manage shell functions")

    completion_parser = subparsers.add_parser(
        "completion", help="Manage repo-tracked shell completion assets"
    )
    completion_subparsers = completion_parser.add_subparsers(
        dest="completion_command", help="Completion commands"
    )
    completion_list_parser = completion_subparsers.add_parser(
        "list", help="List managed completions"
    )
    completion_list_parser.add_argument(
        "--scope", choices=("common", "host"), help="Filter by scope"
    )
    completion_list_parser.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Filter host-scoped entries by host (default: current host)",
    )
    completion_list_parser.add_argument(
        "-C",
        "--context",
        help="Specific shell context to inspect (default: current context)",
    )
    completion_show_parser = completion_subparsers.add_parser(
        "show", help="Show a managed completion entry"
    )
    completion_show_parser.add_argument("name", nargs="?", help="Completion name")
    completion_add_parser = completion_subparsers.add_parser(
        "add", help="Add a managed completion entry"
    )
    completion_add_parser.add_argument("name", nargs="?", help="Completion name")
    completion_add_parser.add_argument(
        "--target-name", help="Command name completed by this file"
    )
    completion_add_parser.add_argument(
        "--scope", choices=("common", "host"), default="common", help="Completion scope"
    )
    completion_add_parser.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Host when using host scope (default: current host)",
    )
    completion_add_parser.add_argument(
        "-C",
        "--context",
        dest="contexts",
        action="append",
        help="Restrict entry to one or more shell contexts",
    )
    completion_add_parser.add_argument(
        "--description", default="", help="Optional description"
    )
    completion_add_parser.add_argument(
        "--kind",
        choices=COMPLETION_KINDS,
        default="zsh",
        help="Completion script kind",
    )
    completion_add_parser.add_argument(
        "--generated-by", help="Shell command that emits the completion script"
    )
    completion_add_parser.add_argument(
        "--binary", help="Optional managed binary name this completion belongs to"
    )
    completion_add_parser.add_argument(
        "--aliases", nargs="*", default=[], help="Optional extra #compdef targets"
    )
    completion_add_parser.add_argument(
        "--tags", nargs="*", default=[], help="Optional tags"
    )
    completion_add_parser.add_argument(
        "--interactive",
        action="store_true",
        help="Prompt for completion details interactively; required when omitting name",
    )
    completion_edit_parser = completion_subparsers.add_parser(
        "edit", help="Open the managed completion in $EDITOR"
    )
    completion_edit_parser.add_argument("name", nargs="?", help="Completion name")
    completion_remove_parser = completion_subparsers.add_parser(
        "remove", help="Remove a managed completion"
    )
    completion_remove_parser.add_argument("name", nargs="?", help="Completion name")
    completion_move_parser = completion_subparsers.add_parser(
        "move", help="Move a completion between common and host scope"
    )
    completion_move_parser.add_argument("name", nargs="?", help="Completion name")
    completion_move_parser.add_argument(
        "--to", choices=("common", "host"), help="Destination scope"
    )
    completion_move_parser.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Destination host when moving to host scope (default: current host)",
    )
    completion_rename_parser = completion_subparsers.add_parser(
        "rename", help="Rename a managed completion"
    )
    completion_rename_parser.add_argument(
        "name", nargs="?", help="Current completion name"
    )
    completion_rename_parser.add_argument(
        "new_name", nargs="?", help="New completion name"
    )
    for command_name in ("enable", "disable", "toggle", "generate"):
        parser_item = completion_subparsers.add_parser(
            command_name, help=f"{command_name.title()} a managed completion"
        )
        parser_item.add_argument("name", nargs="?", help="Completion name")
    completion_doctor_parser = completion_subparsers.add_parser(
        "doctor", help="Diagnose managed completions"
    )
    completion_doctor_parser.add_argument(
        "name", nargs="?", help="Optional completion name"
    )
    completion_doctor_parser.add_argument(
        "--scope", choices=("common", "host"), help="Filter by scope"
    )
    completion_doctor_parser.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Filter host-scoped entries by host (default: current host)",
    )
    completion_doctor_parser.add_argument(
        "-C",
        "--context",
        help="Specific shell context to inspect (default: current context)",
    )
    completion_inventory_parser = completion_subparsers.add_parser(
        "inventory", help="Show orphaned completion files"
    )
    completion_inventory_parser.add_argument(
        "--scope", choices=("common", "host"), help="Filter by scope"
    )
    completion_inventory_parser.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Filter host-scoped entries by host (default: current host)",
    )
    completion_checklist_parser = completion_subparsers.add_parser(
        "checklist", help="Toggle multiple completions from an fzf checklist"
    )
    completion_checklist_parser.add_argument(
        "names", nargs="*", help="Optional completion names to toggle directly"
    )
    completion_checklist_parser.add_argument(
        "--scope", choices=("common", "host"), help="Filter by scope"
    )
    completion_checklist_parser.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Filter host-scoped entries by host (default: current host)",
    )
    completion_checklist_parser.add_argument(
        "-C",
        "--context",
        help="Specific shell context to inspect (default: current context)",
    )

    tool_parser = subparsers.add_parser("tool", help="Manage shell tool integrations")
    tool_subparsers = tool_parser.add_subparsers(
        dest="tool_command", help="Tool commands"
    )
    tool_list_parser = tool_subparsers.add_parser("list", help="List tools")
    tool_list_parser.add_argument(
        "-H", "--for-host", dest="host", help="Specific host to inspect"
    )
    tool_list_parser.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )
    tool_show_parser = tool_subparsers.add_parser("show", help="Show tool metadata")
    tool_show_parser.add_argument("name", nargs="?", help="Tool name")
    tool_show_parser.add_argument(
        "-H", "--for-host", dest="host", help="Specific host to inspect"
    )
    tool_show_parser.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )
    tool_add_parser = tool_subparsers.add_parser("add", help="Add a tool")
    tool_add_parser.add_argument("name", nargs="?", help="Tool name")
    tool_add_parser.add_argument(
        "--interactive",
        action="store_true",
        help="Prompt for tool details interactively",
    )
    tool_subparsers.add_parser("edit", help="Open tools.yaml in $EDITOR")
    tool_remove_parser = tool_subparsers.add_parser("remove", help="Remove a tool")
    tool_remove_parser.add_argument("name", nargs="?", help="Tool name")
    for command_name in (
        "enable",
        "disable",
        "toggle",
        "install",
        "uninstall",
        "update",
    ):
        parser_item = tool_subparsers.add_parser(
            command_name, help=f"{command_name.title()} a tool"
        )
        parser_item.add_argument("name", nargs="?", help="Tool name")
        parser_item.add_argument(
            "-H", "--for-host", dest="host", help="Specific host scope"
        )
        parser_item.add_argument("-C", "--context", help="Specific shell context scope")
    tool_doctor_parser = tool_subparsers.add_parser(
        "doctor", help="Diagnose tool state"
    )
    tool_doctor_parser.add_argument("name", nargs="?", help="Optional tool name")
    tool_doctor_parser.add_argument(
        "-H", "--for-host", dest="host", help="Specific host to inspect"
    )
    tool_doctor_parser.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )
    tool_subparsers.add_parser("check", help="List current tool availability")
    tool_subparsers.add_parser(
        "sync-init", help="Regenerate the managed tool init sourcing file"
    )
    tool_checklist_parser = tool_subparsers.add_parser(
        "checklist", help="Toggle multiple tools from an fzf checklist"
    )
    tool_checklist_parser.add_argument(
        "names", nargs="*", help="Optional tool names to toggle directly"
    )
    tool_checklist_parser.add_argument(
        "-H", "--for-host", dest="host", help="Specific host to inspect"
    )
    tool_checklist_parser.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )

    zsh_parser = subparsers.add_parser("zsh", help="Zsh/Zinit helper commands")
    zsh_subparsers = zsh_parser.add_subparsers(
        dest="zsh_command", help="Zsh subcommands"
    )

    zsh_render_parser = zsh_subparsers.add_parser(
        "render", help="Render zsh and zinit generated files"
    )
    zsh_render_parser.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Specific host to render for (default: current host)",
    )
    zsh_render_parser.add_argument(
        "-C", "--context", help="Specific shell context to render/inspect"
    )
    zsh_render_parser.add_argument(
        "-d",
        "--dry-run",
        action="store_true",
        help="Print what would be written without writing",
    )
    zsh_render_parser.add_argument(
        "-v", "--verbose", action="store_true", help="Verbose output"
    )

    zsh_doctor_parser = zsh_subparsers.add_parser(
        "doctor", help="Validate zsh/zinit setup"
    )
    zsh_doctor_parser.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Specific host to inspect (default: current host)",
    )
    zsh_doctor_parser.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )

    zsh_order_parser = zsh_subparsers.add_parser(
        "source-order", help="Show final zsh source order"
    )
    zsh_order_parser.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Specific host to inspect (default: current host)",
    )
    zsh_order_parser.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )

    zsh_files_parser = zsh_subparsers.add_parser(
        "files", help="Show managed zsh source files and targets"
    )
    zsh_files_parser.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Specific host to inspect (default: current host)",
    )
    zsh_files_parser.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )

    zsh_missing_parser = zsh_subparsers.add_parser(
        "missing",
        help="Show managed zsh source files whose rendered targets are missing",
    )
    zsh_missing_parser.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Specific host to inspect (default: current host)",
    )
    zsh_missing_parser.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )

    zsh_unused_parser = zsh_subparsers.add_parser(
        "unused",
        help="Show configured zsh items inactive for the selected host/context",
    )
    zsh_unused_parser.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Specific host to inspect (default: current host)",
    )
    zsh_unused_parser.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )

    zsh_overrides_parser = zsh_subparsers.add_parser(
        "overrides", help="Show host-specific zsh file target overrides"
    )
    zsh_overrides_parser.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Specific host to inspect (default: current host)",
    )
    zsh_overrides_parser.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )

    zsh_phases_parser = zsh_subparsers.add_parser(
        "phases", help="Show zsh phase counts"
    )
    zsh_phases_parser.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Specific host to inspect (default: current host)",
    )
    zsh_phases_parser.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )

    zsh_why_parser = zsh_subparsers.add_parser(
        "why", help="Explain why a zsh file, target, or plugin is loaded"
    )
    zsh_why_parser.add_argument(
        "item", help="Logical file name, target path, or plugin name"
    )
    zsh_why_parser.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Specific host to inspect (default: current host)",
    )
    zsh_why_parser.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )

    zsh_trace_parser = zsh_subparsers.add_parser(
        "trace", help="Show the resolved startup trace"
    )
    zsh_trace_parser.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Specific host to inspect (default: current host)",
    )
    zsh_trace_parser.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )

    zsh_sources_parser = zsh_subparsers.add_parser(
        "sources", help="Manage sourced shell fragment order"
    )
    zsh_sources_subparsers = zsh_sources_parser.add_subparsers(
        dest="zsh_sources_command", help="Sources commands"
    )
    zsh_sources_list = zsh_sources_subparsers.add_parser(
        "list", help="List resolved source entries"
    )
    zsh_sources_list.add_argument(
        "-H", "--for-host", dest="host", help="Specific host to inspect"
    )
    zsh_sources_list.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )
    zsh_sources_why = zsh_sources_subparsers.add_parser(
        "why", help="Explain a source entry"
    )
    zsh_sources_why.add_argument("item", help="Logical source name")
    zsh_sources_why.add_argument(
        "-H", "--for-host", dest="host", help="Specific host to inspect"
    )
    zsh_sources_why.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )
    for common in ("order", "phase"):
        parser_item = zsh_sources_subparsers.add_parser(
            common, help=f"Set source {common}"
        )
        parser_item.add_argument("item", help="Logical source name")
        if common == "order":
            parser_item.add_argument("order", type=int, help="Order value")
        else:
            parser_item.add_argument(
                "phase", choices=("pre_init", "init", "post_init", "completion")
            )
        source_scope = parser_item.add_mutually_exclusive_group()
        source_scope.add_argument(
            "--common", action="store_true", help="Operate on common scope"
        )
        source_scope.add_argument(
            "--for-host", dest="scope_host", help="Operate on host scope"
        )
    zsh_sources_move = zsh_sources_subparsers.add_parser(
        "move", help="Move a source before or after another"
    )
    zsh_sources_move.add_argument("item", help="Logical source name")
    source_position = zsh_sources_move.add_mutually_exclusive_group(required=True)
    source_position.add_argument("--before", help="Move before another source")
    source_position.add_argument("--after", help="Move after another source")
    source_scope = zsh_sources_move.add_mutually_exclusive_group()
    source_scope.add_argument(
        "--common", action="store_true", help="Operate on common scope"
    )
    source_scope.add_argument(
        "--for-host", dest="scope_host", help="Operate on host scope"
    )
    zsh_sources_normalize = zsh_sources_subparsers.add_parser(
        "normalize", help="Normalize source order values"
    )
    zsh_sources_normalize.add_argument(
        "--write-filename-prefixes",
        action="store_true",
        help="Rename source files to match normalized order",
    )

    zsh_startup_parser = zsh_subparsers.add_parser(
        "startup", help="Startup planning and diagnostics"
    )
    zsh_startup_subparsers = zsh_startup_parser.add_subparsers(
        dest="zsh_startup_command", help="Startup commands"
    )
    zsh_startup_plan = zsh_startup_subparsers.add_parser(
        "plan", help="Show the resolved startup plan"
    )
    zsh_startup_plan.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Specific host to inspect (default: current host)",
    )
    zsh_startup_plan.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )
    zsh_startup_doctor = zsh_startup_subparsers.add_parser(
        "doctor", help="Diagnose startup issues"
    )
    zsh_startup_doctor.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Specific host to inspect (default: current host)",
    )
    zsh_startup_doctor.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )
    zsh_startup_trace = zsh_startup_subparsers.add_parser(
        "trace", help="Show the resolved startup trace"
    )
    zsh_startup_trace.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Specific host to inspect (default: current host)",
    )
    zsh_startup_trace.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )
    zsh_startup_why = zsh_startup_subparsers.add_parser(
        "why", help="Explain why a startup item is present"
    )
    zsh_startup_why.add_argument(
        "item", help="Logical file name, target path, or plugin name"
    )
    zsh_startup_why.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Specific host to inspect (default: current host)",
    )
    zsh_startup_why.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )

    zsh_mode_parser = zsh_subparsers.add_parser(
        "mode", help="Manage zsh plugin resolution mode"
    )
    zsh_mode_subparsers = zsh_mode_parser.add_subparsers(
        dest="zsh_mode_command", help="Mode commands"
    )
    zsh_mode_set = zsh_mode_subparsers.add_parser("set", help="Set manifest mode")
    zsh_mode_set.add_argument("mode", choices=("groups", "individual"))

    zsh_hook_parser = zsh_subparsers.add_parser(
        "hook", help="Manage the dotcli hook in ~/.zshrc"
    )
    zsh_hook_subparsers = zsh_hook_parser.add_subparsers(
        dest="zsh_hook_command", help="Hook commands"
    )
    zsh_hook_subparsers.add_parser("status", help="Show hook status")
    zsh_hook_subparsers.add_parser("install", help="Install or update the managed hook")
    zsh_hook_subparsers.add_parser("remove", help="Remove the managed hook")

    zsh_completion_parser = zsh_subparsers.add_parser(
        "completion", help="dotcli zsh completion helpers"
    )
    zsh_completion_subparsers = zsh_completion_parser.add_subparsers(
        dest="zsh_completion_command", help="Completion commands"
    )
    zsh_completion_subparsers.add_parser("script", help="Print zsh completion script")
    zsh_completion_subparsers.add_parser(
        "install",
        help="Install zsh completion file into Dotcli's managed fpath directory",
    )
    zsh_completion_doctor = zsh_completion_subparsers.add_parser(
        "doctor", help="Diagnose why zsh completion is not working"
    )
    zsh_completion_doctor.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Specific host to inspect (default: current host)",
    )
    zsh_completion_doctor.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )
    zsh_completion_candidates = zsh_completion_subparsers.add_parser(
        "candidates", help=argparse.SUPPRESS
    )
    zsh_completion_candidates.add_argument("context", help=argparse.SUPPRESS)
    zsh_completion_candidates.add_argument("query", nargs="?", help=argparse.SUPPRESS)
    zsh_completion_candidates.add_argument(
        "-H", "--for-host", dest="host", help=argparse.SUPPRESS
    )
    zsh_completion_candidates.add_argument(
        "-C", "--runtime-context", dest="runtime_context", help=argparse.SUPPRESS
    )

    zsh_plugins_parser = zsh_subparsers.add_parser(
        "plugins", help="Manage zinit plugins"
    )
    zsh_plugins_subparsers = zsh_plugins_parser.add_subparsers(
        dest="zsh_plugins_command", help="Plugin commands"
    )

    zsh_plugins_list = zsh_plugins_subparsers.add_parser(
        "list", help="List configured plugins"
    )
    zsh_plugins_list.add_argument(
        "-H", "--for-host", dest="host", help="Specific host to inspect"
    )
    zsh_plugins_list.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )

    for plugin_command in ("enable", "disable", "toggle", "remove"):
        plugin_parser = zsh_plugins_subparsers.add_parser(
            plugin_command, help=f"{plugin_command.title()} a plugin"
        )
        plugin_parser.add_argument("plugin", nargs="?", help="Plugin name to change")
        plugin_parser.add_argument(
            "-g", "--group", help="Plugin group for disambiguation"
        )
        plugin_parser.add_argument(
            "-H",
            "--for-host",
            dest="host",
            help="Apply the change for a specific host via exclude_hosts",
        )
        plugin_parser.add_argument(
            "--pattern",
            help="Apply the change to all plugins matching a shell-style pattern",
        )

    zsh_plugins_add = zsh_plugins_subparsers.add_parser("add", help="Add a plugin")
    zsh_plugins_add.add_argument("plugin", nargs="?", help="Plugin name to add")
    zsh_plugins_add.add_argument("-g", "--group", help="Destination plugin group")
    zsh_plugins_add.add_argument(
        "--phase",
        choices=("pre_init", "init", "post_init", "completion"),
        help="Plugin phase override",
    )
    zsh_plugins_add.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Limit plugin to a specific host via only_hosts",
    )
    zsh_plugins_add.add_argument("--order", type=int, help="Explicit plugin order")
    zsh_plugins_add.add_argument("--before", help="Insert before another plugin")
    zsh_plugins_add.add_argument("--after", help="Insert after another plugin")
    zsh_plugins_add.add_argument(
        "--interactive",
        action="store_true",
        help="Prompt for plugin details interactively",
    )

    zsh_plugins_checklist = zsh_plugins_subparsers.add_parser(
        "checklist", help="Toggle multiple plugins from an fzf checklist"
    )
    zsh_plugins_checklist.add_argument(
        "plugins", nargs="*", help="Optional plugin names to toggle directly"
    )
    zsh_plugins_checklist.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Inspect plugin activity for a specific host",
    )
    zsh_plugins_checklist.add_argument(
        "-C", "--context", help="Inspect plugin activity for a specific shell context"
    )

    zsh_plugins_move = zsh_plugins_subparsers.add_parser(
        "move", help="Move a plugin to another group"
    )
    zsh_plugins_move.add_argument("plugin", help="Plugin name to move")
    zsh_plugins_move.add_argument(
        "destination_group", nargs="?", help="Destination group name"
    )
    zsh_plugins_move.add_argument(
        "-g", "--group", help="Source group for disambiguation"
    )
    zsh_plugins_move.add_argument("--before", help="Insert before another plugin")
    zsh_plugins_move.add_argument("--after", help="Insert after another plugin")

    zsh_plugins_order = zsh_plugins_subparsers.add_parser(
        "order", help="Set a plugin order"
    )
    zsh_plugins_order.add_argument("plugin", help="Plugin name")
    zsh_plugins_order.add_argument("order", type=int, help="Numeric plugin order")
    zsh_plugins_order.add_argument(
        "-g", "--group", help="Plugin group for disambiguation"
    )

    zsh_plugins_why = zsh_plugins_subparsers.add_parser(
        "why", help="Explain plugin resolution"
    )
    zsh_plugins_why.add_argument("plugin", help="Plugin name")
    zsh_plugins_why.add_argument(
        "-H", "--for-host", dest="host", help="Specific host to inspect"
    )
    zsh_plugins_why.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )

    zsh_plugins_lucid = zsh_plugins_subparsers.add_parser(
        "lucid", help="Set a plugin zinit lucid flag"
    )
    zsh_plugins_lucid.add_argument("plugin", help="Plugin name")
    zsh_plugins_lucid.add_argument("state", choices=("on", "off"))
    zsh_plugins_lucid.add_argument(
        "-g", "--group", help="Plugin group for disambiguation"
    )

    zsh_plugins_lazy = zsh_plugins_subparsers.add_parser(
        "lazy", help="Set a plugin zinit wait value"
    )
    zsh_plugins_lazy.add_argument("plugin", help="Plugin name")
    zsh_plugins_lazy.add_argument("wait", type=int, help="zinit wait value")
    zsh_plugins_lazy.add_argument(
        "-g", "--group", help="Plugin group for disambiguation"
    )

    zsh_plugins_phase = zsh_plugins_subparsers.add_parser(
        "phase", help="Set a plugin phase"
    )
    zsh_plugins_phase.add_argument("plugin", help="Plugin name")
    zsh_plugins_phase.add_argument(
        "phase", choices=("pre_init", "init", "post_init", "completion")
    )
    zsh_plugins_phase.add_argument(
        "-g", "--group", help="Plugin group for disambiguation"
    )

    zsh_groups_parser = zsh_subparsers.add_parser("groups", help="Manage plugin groups")
    zsh_groups_subparsers = zsh_groups_parser.add_subparsers(
        dest="zsh_groups_command", help="Group commands"
    )

    zsh_groups_list = zsh_groups_subparsers.add_parser(
        "list", help="List configured groups"
    )
    zsh_groups_list.add_argument(
        "-H", "--for-host", dest="host", help="Specific host to inspect"
    )
    zsh_groups_list.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )

    for group_command in ("enable", "disable", "toggle", "remove"):
        group_parser = zsh_groups_subparsers.add_parser(
            group_command, help=f"{group_command.title()} a group"
        )
        group_parser.add_argument("group", nargs="?", help="Group name to change")
        group_parser.add_argument(
            "-H",
            "--for-host",
            dest="host",
            help="Apply the toggle for a specific host via exclude_hosts",
        )

    zsh_groups_add = zsh_groups_subparsers.add_parser("add", help="Add a group")
    zsh_groups_add.add_argument("group", nargs="?", help="Group name to add")
    zsh_groups_add.add_argument(
        "--phase",
        choices=("pre_init", "init", "post_init", "completion"),
        help="Default phase for group plugins",
    )
    zsh_groups_add.add_argument("--description", help="Optional group description")
    zsh_groups_add.add_argument("--order", type=int, help="Group ordering number")
    zsh_groups_add.add_argument(
        "--interactive",
        action="store_true",
        help="Prompt for group details interactively",
    )

    zsh_groups_checklist = zsh_groups_subparsers.add_parser(
        "checklist", help="Toggle multiple groups from an fzf checklist"
    )
    zsh_groups_checklist.add_argument(
        "groups", nargs="*", help="Optional group names to toggle directly"
    )
    zsh_groups_checklist.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Inspect group activity for a specific host",
    )
    zsh_groups_checklist.add_argument(
        "-C", "--context", help="Inspect group activity for a specific shell context"
    )

    zsh_groups_rename = zsh_groups_subparsers.add_parser(
        "rename", help="Rename a group"
    )
    zsh_groups_rename.add_argument("group", help="Current group name")
    zsh_groups_rename.add_argument("new_name", help="New group name")

    zsh_groups_order = zsh_groups_subparsers.add_parser(
        "order", help="Set a group order"
    )
    zsh_groups_order.add_argument("group", help="Group name")
    zsh_groups_order.add_argument("order", type=int, help="Numeric group order")

    zsh_groups_why = zsh_groups_subparsers.add_parser(
        "why", help="Explain group resolution"
    )
    zsh_groups_why.add_argument("group", help="Group name")
    zsh_groups_why.add_argument(
        "-H", "--for-host", dest="host", help="Specific host to inspect"
    )
    zsh_groups_why.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )

    zsh_zinit_parser = zsh_subparsers.add_parser(
        "zinit", help="Explicit zinit inspection helpers"
    )
    zsh_zinit_subparsers = zsh_zinit_parser.add_subparsers(
        dest="zsh_zinit_command", help="Zinit commands"
    )
    zsh_zinit_doctor = zsh_zinit_subparsers.add_parser(
        "doctor", help="Validate zinit/plugin manifest setup"
    )
    zsh_zinit_doctor.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Specific host to inspect (default: current host)",
    )
    zsh_zinit_doctor.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )
    zsh_zinit_order = zsh_zinit_subparsers.add_parser(
        "order", help="Show plugin load order only"
    )
    zsh_zinit_order.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Specific host to inspect (default: current host)",
    )
    zsh_zinit_order.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )
    zsh_zinit_blocks = zsh_zinit_subparsers.add_parser(
        "blocks", help="Show generated zinit blocks by phase"
    )
    zsh_zinit_blocks.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Specific host to inspect (default: current host)",
    )
    zsh_zinit_blocks.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )
    zsh_zinit_why = zsh_zinit_subparsers.add_parser(
        "why", help="Explain why a plugin is loaded"
    )
    zsh_zinit_why.add_argument("plugin", help="Plugin name")
    zsh_zinit_why.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Specific host to inspect (default: current host)",
    )
    zsh_zinit_why.add_argument(
        "-C", "--context", help="Specific shell context to inspect"
    )
    zsh_zinit_subparsers.add_parser(
        "completions", help="Show completion-related zinit plugins"
    )

    generate_parser = subparsers.add_parser(
        "generate", help="Generate manifests and active shell output"
    )
    generate_parser.add_argument(
        "-H", "--for-host", help="Generate active output for this host"
    )
    generate_parser.add_argument(
        "-a",
        "--all-hosts",
        action="store_true",
        help="Regenerate compatibility sourcing files for all enabled hosts",
    )
    generate_parser.add_argument(
        "-v", "--verbose", "-V", action="store_true", help="Verbose output"
    )
    generate_parser.add_argument(
        "-q", "--quiet", action="store_true", help="No output at all"
    )
    generate_parser.add_argument(
        "-d",
        "--dry-run",
        action="store_true",
        help="Print what would be done without doing it",
    )
    generate_parser.add_argument(
        "-r",
        "--refresh",
        action="store_true",
        help="Regenerate even when no input changes are detected",
    )
    generate_parser.add_argument(
        "-D",
        "--delete-generated",
        action="store_true",
        help="Delete existing generated shell files before regenerating",
    )

    apply_parser = subparsers.add_parser(
        "apply", help="Generate and apply the selected local host"
    )
    apply_parser.add_argument(
        "-H", "--for-host", help="Apply the selected host to the current HOME"
    )
    apply_parser.add_argument(
        "-v", "--verbose", "-V", action="store_true", help="Verbose output"
    )
    apply_parser.add_argument(
        "-q", "--quiet", action="store_true", help="No output at all"
    )
    apply_parser.add_argument(
        "-d",
        "--dry-run",
        action="store_true",
        help="Print what would be done without doing it",
    )
    apply_parser.add_argument(
        "-r",
        "--refresh",
        action="store_true",
        help="Regenerate even when no input changes are detected",
    )
    apply_parser.add_argument(
        "-f",
        "--force",
        action="store_true",
        help="Back up and replace unmanaged existing targets",
    )

    # Symlinks subcommand
    symlinks_parser = subparsers.add_parser(
        "symlinks", help="Create symlinks from config"
    )
    symlinks_subparsers = symlinks_parser.add_subparsers(
        dest="symlinks_command", help="Symlinks subcommands"
    )

    # Symlinks info subcommand
    symlinks_subparsers.add_parser(
        "info", help="Show current created symlinks and their status"
    )

    # Symlinks create subcommand
    symlinks_create_parser = symlinks_subparsers.add_parser(
        "create", help="Create symlinks"
    )
    symlinks_create_parser.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Specific host to create symlinks for (default: current host)",
    )
    symlinks_create_parser.add_argument(
        "-a",
        "--all-hosts",
        dest="all",
        action="store_true",
        help="Create symlinks for all hosts",
    )
    symlinks_create_parser.add_argument(
        "-d",
        "--dry-run",
        action="store_true",
        help="Print what would be done without doing it",
    )
    symlinks_create_parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Verbose output showing source and target paths",
    )
    symlinks_create_parser.add_argument(
        "-q", "--quiet", action="store_true", help="No output at all"
    )
    symlinks_create_parser.add_argument(
        "-f",
        "--force",
        action="store_true",
        help="Back up and replace unmanaged existing targets",
    )

    # Rsync subcommand
    rsync_parser = subparsers.add_parser(
        "rsync",
        help="Rsync operations for syncing dotfiles and executing commands on hosts",
    )
    rsync_subparsers = rsync_parser.add_subparsers(
        dest="rsync_command", help="Rsync subcommands"
    )

    # Rsync sync subcommand
    rsync_sync_parser = rsync_subparsers.add_parser(
        "sync", help="Sync dotfiles to remote hosts"
    )
    rsync_sync_parser.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Specific host to sync to (default: current host)",
    )
    rsync_sync_parser.add_argument(
        "-a", "--all-hosts", dest="all", action="store_true", help="Sync to all hosts"
    )
    rsync_sync_parser.add_argument(
        "-d",
        "--dry-run",
        action="store_true",
        help="Print what would be done without doing it",
    )
    rsync_sync_parser.add_argument(
        "-v", "--verbose", action="store_true", help="Verbose output"
    )

    # Rsync exec subcommand
    rsync_exec_parser = rsync_subparsers.add_parser(
        "exec", help="Execute command on remote hosts"
    )
    rsync_exec_parser.add_argument(
        "-H",
        "--for-host",
        dest="host",
        help="Specific host to execute on (default: current host)",
    )
    rsync_exec_parser.add_argument(
        "-a",
        "--all-hosts",
        dest="all",
        action="store_true",
        help="Execute on all hosts",
    )
    rsync_exec_parser.add_argument(
        "-c",
        "--command",
        dest="remote_command",
        required=True,
        help="Command to execute on the host",
    )
    rsync_exec_parser.add_argument(
        "-d",
        "--dry-run",
        action="store_true",
        help="Print what would be done without doing it",
    )
    rsync_exec_parser.add_argument(
        "-v", "--verbose", action="store_true", help="Verbose output"
    )

    # Git subcommand
    git_parser = subparsers.add_parser(
        "git", help="Git operations for pushing and pulling the repo"
    )
    git_subparsers = git_parser.add_subparsers(
        dest="git_command", help="Git subcommands"
    )

    # Git push subcommand
    git_push_parser = git_subparsers.add_parser(
        "push", help="Publish the current branch to one configured remote"
    )
    git_push_parser.add_argument(
        "-d",
        "--dry-run",
        action="store_true",
        help="Print what would be done without doing it",
    )
    git_push_parser.add_argument(
        "-v", "--verbose", action="store_true", help="Verbose output"
    )
    git_push_parser.add_argument(
        "-m",
        "--message",
        default="dotcli update",
        help="Commit message to use before pushing (default: dotcli update)",
    )
    git_push_parser.add_argument(
        "-H",
        "--host",
        dest="hosts",
        action="append",
        default=[],
        help="Run dotcli git pull on this host after a successful push; repeat for multiple hosts",
    )
    git_push_parser.add_argument(
        "--auto-add",
        dest="auto_add",
        action="store_true",
        help=("Stage all unstaged and untracked files before committing and pushing"),
    )
    git_push_parser.add_argument(
        "-a",
        "--all-hosts",
        dest="all",
        action="store_true",
        help="Run dotcli git pull on enabled non-chroot hosts after a successful push",
    )

    # Git pull subcommand
    git_pull_parser = git_subparsers.add_parser(
        "pull", help="Fast-forward from the configured upstream branch"
    )
    git_pull_parser.add_argument(
        "-a",
        "--all-hosts",
        dest="all",
        action="store_true",
        help="Pull from all enabled non-chroot hosts before local pull",
    )
    git_pull_parser.add_argument(
        "-d",
        "--dry-run",
        action="store_true",
        help="Print what would be done without doing it",
    )
    git_pull_parser.add_argument(
        "-v", "--verbose", action="store_true", help="Verbose output"
    )

    # Git status subcommand
    git_status_parser = git_subparsers.add_parser(
        "status", help="Show local Git status without contacting remotes"
    )
    git_status_parser.add_argument(
        "-d",
        "--dry-run",
        action="store_true",
        help="Print what would be done without doing it",
    )
    git_status_parser.add_argument(
        "-v", "--verbose", action="store_true", help="Verbose output"
    )

    # Git resolve subcommand
    git_resolve_parser = git_subparsers.add_parser(
        "resolve", help="Resolve conflicts using Git index stage 3 (theirs)"
    )
    git_resolve_parser.add_argument(
        "-d",
        "--dry-run",
        action="store_true",
        help="Print what would be done without doing it",
    )
    git_resolve_parser.add_argument(
        "-v", "--verbose", action="store_true", help="Verbose output"
    )

    git_subparsers.add_parser(
        "recovery", help="Inspect interrupted Git operations without writing"
    )
    git_continue = git_subparsers.add_parser(
        "continue", help="Continue an explicitly reviewed Git operation"
    )
    git_continue.add_argument(
        "--review", required=True, help="Exact review digest from git recovery"
    )
    git_continue.add_argument(
        "--yes", action="store_true", required=True, help="Approve native continuation"
    )

    web_parser = subparsers.add_parser("web", help="Launch the local web UI")
    web_parser.add_argument(
        "--host", default="127.0.0.1", help="Bind host for the local web server"
    )
    web_parser.add_argument(
        "--port", type=int, default=8080, help="Bind port for the local web server"
    )
    web_parser.add_argument(
        "--reload", action="store_true", help="Enable auto-reload for development"
    )

    return ParserBundle(
        parser=parser,
        host_parser=host_parser,
        symlinks_parser=symlinks_parser,
        rsync_parser=rsync_parser,
        git_parser=git_parser,
        completion_parser=completion_parser,
        bin_parser=bin_parser,
        tool_parser=tool_parser,
        zsh_parser=zsh_parser,
        alias_parser=alias_parser,
        env_parser=env_parser,
        function_parser=function_parser,
    )


def normalize_argv(argv: list[str] | None = None) -> list[str]:
    return list(sys.argv[1:] if argv is None else argv)


def parse_cli_args(
    argv: list[str] | None = None,
) -> tuple[ParserBundle, argparse.Namespace]:
    bundle = build_parser()
    args = bundle.parser.parse_args(normalize_argv(argv))
    return bundle, args
