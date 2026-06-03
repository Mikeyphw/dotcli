from argparse import Namespace

from rich.console import Console

from dotcli.cli.dispatch import handle_symlinks_command


def test_handle_symlinks_command_uses_shared_cli_symlink_flow(monkeypatch):
    summary = {"summary": "1 host(s), 2 planned symlink(s)", "selected_hosts": ["alpha"], "current_host": "alpha"}
    mutation = {"created": 1, "skipped": 0, "errors": 0, "dry_run": True, "error_messages": []}
    calls = []

    monkeypatch.setattr("dotcli.cli.dispatch.plan_cli_symlinks", lambda **kwargs: (calls.append(("plan", kwargs)) or (summary, {"alpha": [1, 2]})))
    monkeypatch.setattr("dotcli.cli.dispatch.apply_cli_symlink_plan", lambda plan, **kwargs: (calls.append(("apply", kwargs)) or mutation))
    monkeypatch.setattr("dotcli.cli.dispatch.render_cli_symlink_result", lambda console, summary, mutation: calls.append(("render", summary, mutation)))

    exit_code = handle_symlinks_command(
        Namespace(symlinks_command="create", host=None, all=False, dry_run=True, force=False, quiet=False),
        console=Console(record=True),
        parser=type("Parser", (), {"print_help": lambda self: None})(),
    )

    assert exit_code == 0
    assert [item[0] for item in calls] == ["plan", "apply", "render"]
