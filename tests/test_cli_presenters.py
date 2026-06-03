from io import StringIO

from rich.console import Console

from dotcli.cli.presenters import (
    print_error,
    print_success,
    render_bin_details,
    render_bin_rows,
    render_completion_details,
    render_completion_rows,
    render_data_table,
    render_key_value_table,
    render_text_sections,
    render_tool_availability,
    render_tool_doctor,
    render_zinit_completion_plugins,
    render_zinit_order,
    render_zinit_why,
)
from dotcli.errors import ValidationError


def make_console():
    stream = StringIO()
    return Console(file=stream, force_terminal=False, color_system=None, width=120), stream


def test_render_key_value_table_prints_fields():
    console, stream = make_console()
    render_key_value_table(console, "Thing", [("name", "demo"), ("enabled", True)])
    output = stream.getvalue()
    assert "Thing" in output
    assert "name" in output
    assert "demo" in output


def test_render_data_table_prints_rows():
    console, stream = make_console()
    render_data_table(console, "Rows", [{"header": "Name", "key": "name"}], [{"name": "demo"}])
    output = stream.getvalue()
    assert "Rows" in output
    assert "demo" in output


def test_render_bin_rows_prints_detailed_fields():
    console, stream = make_console()
    render_bin_rows(console, [{"name": "tool", "scope": "common", "host": "", "enabled": True, "asset_kind": "script", "path": "/tmp/tool", "executable": True, "language": "python", "interpreter": "python3", "completion_status": "ok", "completion_path": "/tmp/_tool", "backup_local": True, "git_status": "clean"}], detailed=True)
    output = stream.getvalue()
    assert "Managed Binaries" in output
    assert "tool" in output
    assert "python3" in output
    assert "yes" in output
    assert "python3" in output


def test_render_bin_details_prints_aliases():
    console, stream = make_console()
    render_bin_details(console, "tool", {"name": "tool", "aliases": ["t", "tl"], "path": "/tmp/tool"})
    output = stream.getvalue()
    assert "Binary: tool" in output
    assert "t, tl" in output


def test_render_completion_rows_prints_title_and_target():
    console, stream = make_console()
    render_completion_rows(console, [{"name": "demo", "target_name": "dotcli", "scope": "common", "host": "", "enabled": True, "kind": "zsh", "binary": "dotcli"}], host_name="laptop", context_name="user")
    output = stream.getvalue()
    assert "Managed Completions (laptop:user)" in output
    assert "dotcli" in output


def test_render_completion_details_prints_values():
    console, stream = make_console()
    render_completion_details(console, "demo", {"name": "demo", "kind": "zsh"})
    output = stream.getvalue()
    assert "Completion: demo" in output
    assert "zsh" in output


def test_print_error_formats_typed_errors():
    console, stream = make_console()
    print_error(console, ValidationError("bad input"))
    assert "bad input" in stream.getvalue()


def test_print_success_formats_message():
    console, stream = make_console()
    print_success(console, "done")
    assert "done" in stream.getvalue()



def test_render_zinit_order_and_why():
    console, stream = make_console()
    rows = [{"phase": "init", "group": "core", "plugin": "zdharma-continuum/fast-syntax-highlighting", "active_for_host": True}]
    render_zinit_order(console, rows, host_name="host1", context_name="default")
    render_zinit_why(console, {"group": "core", "phase": "init"}, host_name="host1", context_name="default")
    output = stream.getvalue()
    assert "Zinit Order" in output
    assert "fast-syntax-highlighting" in output
    assert "Zinit Why" in output


def test_render_zinit_completion_plugins_and_text_sections():
    console, stream = make_console()
    rows = [
        {"group": "completion", "plugin": "zsh-users/zsh-completions", "phase": "late", "active_for_host": True},
        {"group": "misc", "plugin": "other/plugin", "phase": "late", "active_for_host": False},
    ]
    render_zinit_completion_plugins(console, rows, host_name="host1", context_name="default")
    render_text_sections(console, [("late", "source ~/.zcompdump")])
    output = stream.getvalue()
    assert "Zinit Completion Plugins" in output
    assert "zsh-completions" in output
    assert "source ~/.zcompdump" in output


def test_render_tool_views():
    console, stream = make_console()
    rows = [{"name": "fd", "available": True, "active_for_host": True, "problems": []}]
    render_tool_doctor(console, rows, host_name="host1", context_name="default")
    render_tool_availability(console, rows, host_name="host1", context_name="default")
    output = stream.getvalue()
    assert "Tool Doctor" in output
    assert "Tool Availability" in output
    assert "fd" in output
