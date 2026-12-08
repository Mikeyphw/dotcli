from __future__ import annotations

import argparse
from argparse import Namespace
from io import StringIO
from pathlib import Path

import pytest
from rich.console import Console

from dotcli import zsh
from dotcli.cli import dispatch
from dotcli.cli.dispatch import handle_completion_command, handle_symlinks_command
from dotcli.cli.parser import RichArgumentParser, build_parser
from dotcli.cli.presenters import render_host_info
from dotcli.cli.symlinks import render_cli_symlink_result


def _visible_subcommands(parser: argparse.ArgumentParser) -> list[str]:
    action = next(
        item
        for item in parser._actions
        if isinstance(item, argparse._SubParsersAction)
    )
    hidden = {
        subaction.dest
        for subaction in action._get_subactions()
        if subaction.help is argparse.SUPPRESS
    }
    return sorted(name for name in action.choices if name not in hidden)


def test_ov21_hook_duplicate_is_canonicalized_and_remove_is_idempotent(tmp_path):
    target = tmp_path / ".zshrc"
    body = zsh._managed_hook_body()
    target.write_text(f"before\n{body}\nmiddle\n{body}\nafter\n", encoding="utf-8")

    assert zsh.hook_status(target)["status"] == "duplicate"
    installed = zsh.install_hook(target)
    assert installed["status"] == "installed"
    content = target.read_text(encoding="utf-8")
    assert content.count(zsh.HOOK_START) == 1
    assert content.count(zsh.HOOK_END) == 1
    assert "before" in content and "middle" in content and "after" in content

    removed = zsh.remove_hook(target)
    assert removed["removed"] is True
    assert zsh.HOOK_START not in target.read_text(encoding="utf-8")
    assert zsh.remove_hook(target)["removed"] is False


@pytest.mark.parametrize(
    "content",
    [
        f"x\n{zsh.HOOK_START}\nunterminated\n",
        f"x\n{zsh.HOOK_END}\n",
        f"x\n{zsh.HOOK_END}\n{zsh.HOOK_START}\n",
        f"{zsh.HOOK_START}\n{zsh.HOOK_START}\n{zsh.HOOK_END}\n",
    ],
)
def test_ov21_hook_malformed_markers_fail_closed(tmp_path, content):
    target = tmp_path / ".zshrc"
    target.write_text(content, encoding="utf-8")
    assert zsh.hook_status(target)["status"] == "malformed"
    before = target.read_bytes()
    with pytest.raises(ValueError, match="Malformed Dotcli Zsh hook markers"):
        zsh.install_hook(target)
    assert target.read_bytes() == before
    with pytest.raises(ValueError, match="Malformed Dotcli Zsh hook markers"):
        zsh.remove_hook(target)
    assert target.read_bytes() == before


def test_ov21_completion_install_uses_dotcli_managed_fpath(tmp_path, monkeypatch):
    monkeypatch.setattr(zsh.Path, "home", classmethod(lambda cls: tmp_path))
    result = zsh.completion_install()
    expected = tmp_path / ".completions" / "common" / "_dotcli"
    assert result["path"] == expected
    assert expected.exists()
    assert "compdef _dotcli dotcli" in expected.read_text(encoding="utf-8")


def test_ov21_completion_top_level_and_subcommands_derive_from_parser():
    bundle = build_parser()
    assert zsh.completion_candidates("commands") == _visible_subcommands(bundle.parser)

    zsh_action = next(
        item
        for item in bundle.parser._actions
        if isinstance(item, argparse._SubParsersAction)
    )
    zsh_parser = zsh_action.choices["zsh"]
    assert zsh.completion_candidates("zsh_commands") == _visible_subcommands(zsh_parser)
    assert "config" in zsh.completion_candidates("commands")
    assert "web" in zsh.completion_candidates("commands")
    assert "candidates" not in zsh.completion_candidates("zsh_completion_commands")


def test_ov21_completion_script_has_reachable_scope_and_target_context_forwarding():
    script = zsh.completion_script()
    assert "--scope|--to)" in script
    assert "bin:add)" not in script
    assert "completion:add)" not in script
    assert "bin:move)" not in script
    assert "--for-host" in script
    assert "--runtime-context" in script
    assert "_dotcli_selected_value -H --for-host" in script
    assert "_dotcli_selected_value -C --context" in script


def test_ov21_dynamic_candidates_use_selected_host_and_context(monkeypatch):
    calls = []

    def fake_source_rows(host, context="user"):
        calls.append(("rows", host, context))
        return [{"logical_name": "remote-source"}]

    def fake_source_order(host, context="user"):
        calls.append(("order", host, context))
        return [{"logical_name": "remote-startup"}]

    monkeypatch.setattr(zsh, "source_rows", fake_source_rows)
    monkeypatch.setattr(zsh, "source_order", fake_source_order)

    assert zsh.completion_candidates(
        "source_names", host="remote", runtime_context="sudo"
    ) == ["remote-source"]
    assert zsh.completion_candidates(
        "startup_targets", host="remote", runtime_context="sudo"
    ) == ["remote-startup"]
    assert calls == [("rows", "remote", "sudo"), ("order", "remote", "sudo")]


def test_ov21_completion_doctor_scope_reaches_domain_handler():
    seen = {}

    def doctor(name=None, **kwargs):
        seen.update(name=name, **kwargs)
        return []

    def noop(*args, **kwargs):
        return None

    args = Namespace(
        completion_command="doctor",
        name=None,
        scope="host",
        host="remote",
        context="sudo",
    )
    handle_completion_command(
        args,
        console=Console(record=True),
        parser=object(),
        resolve_runtime=lambda host, context: {"host": host, "context": context},
        managed_completion_rows_fn=noop,
        render_table=noop,
        completion_names_fn=list,
        pick_or_prompt_name=noop,
        guarded=lambda fn, *a, **k: fn(*a, **k),
        show_completion_fn=noop,
        render_kv_table=noop,
        add_completion_fn=noop,
        open_in_editor=noop,
        edit_completion_targets_fn=noop,
        remove_completion_fn=noop,
        move_completion_fn=noop,
        rename_completion_fn=noop,
        set_completion_enabled_fn=noop,
        generate_managed_completion_fn=noop,
        managed_completion_doctor_fn=doctor,
        completion_inventory_fn=noop,
        checklist_options=noop,
        run_fzf_multi=noop,
        run_fzf=noop,
    )
    assert seen == {
        "name": None,
        "scope": "host",
        "host": "remote",
        "context": "sudo",
    }


def test_ov22_mode_set_rolls_back_manifest_and_runtime_on_render_failure(tmp_path, monkeypatch):
    manifest = tmp_path / "zsh_plugins.yaml"
    generated = tmp_path / "generated"
    generated.mkdir()
    current = generated / "current.zsh"
    manifest.write_text("mode: groups\n", encoding="utf-8")
    current.write_text("old runtime\n", encoding="utf-8")

    monkeypatch.setattr(dispatch, "zsh_plugins_file", lambda: manifest)
    monkeypatch.setattr(dispatch, "generated_shell_dir", lambda: generated)

    def set_mode(mode):
        manifest.write_text(f"mode: {mode}\n", encoding="utf-8")
        return {"mode": mode}

    def render(host, *, dry_run=False, context=None):
        from dotcli.asset_transactions import FilesystemTransaction
        with FilesystemTransaction([current]) as transaction:
            current.write_text("new runtime\n", encoding="utf-8")
            transaction.commit()
        raise RuntimeError("render failed")

    with pytest.raises(RuntimeError, match="render failed"):
        dispatch.set_zsh_mode_and_render(
            "individual",
            host_name="alpha",
            context_name="user",
            set_mode_fn=set_mode,
            render_zsh_fn=render,
        )
    assert manifest.read_text(encoding="utf-8") == "mode: groups\n"
    assert current.read_text(encoding="utf-8") == "old runtime\n"


def test_ov22_mode_set_uses_resolved_host_context_and_commits(tmp_path, monkeypatch):
    manifest = tmp_path / "zsh_plugins.yaml"
    generated = tmp_path / "generated"
    manifest.write_text("mode: groups\n", encoding="utf-8")
    calls = []
    monkeypatch.setattr(dispatch, "zsh_plugins_file", lambda: manifest)
    monkeypatch.setattr(dispatch, "generated_shell_dir", lambda: generated)

    def set_mode(mode):
        manifest.write_text(f"mode: {mode}\n", encoding="utf-8")
        return {"mode": mode}

    def render(host, *, dry_run=False, context=None):
        generated.mkdir(parents=True, exist_ok=True)
        (generated / "current.zsh").write_text("new\n", encoding="utf-8")
        calls.append((host, context, dry_run))

    result = dispatch.set_zsh_mode_and_render(
        "individual",
        host_name="remote",
        context_name="sudo",
        set_mode_fn=set_mode,
        render_zsh_fn=render,
    )
    assert result == {"mode": "individual"}
    assert calls == [("remote", "sudo", False)]
    assert manifest.read_text(encoding="utf-8") == "mode: individual\n"


def test_ov22_symlink_verbose_is_observable(monkeypatch):
    seen = {}
    summary = {
        "summary": "1 host(s), 1 planned symlink(s)",
        "selected_hosts": ["alpha"],
        "current_host": "alpha",
    }
    mutation = {
        "created": 1,
        "skipped": 0,
        "removed": 0,
        "errors": 0,
        "dry_run": True,
        "error_messages": [],
        "ok": True,
    }
    monkeypatch.setattr(dispatch, "plan_cli_symlinks", lambda **kwargs: (summary, {"alpha": []}))
    monkeypatch.setattr(dispatch, "apply_cli_symlink_plan", lambda *a, **k: mutation)

    def render(console, *, summary, mutation, verbose=False):
        seen["verbose"] = verbose

    monkeypatch.setattr(dispatch, "render_cli_symlink_result", render)
    code = handle_symlinks_command(
        Namespace(
            symlinks_command="create",
            host=None,
            all=False,
            dry_run=True,
            force=False,
            quiet=False,
            verbose=True,
        ),
        console=Console(record=True),
        parser=object(),
    )
    assert code == 0
    assert seen["verbose"] is True


def test_ov22_symlink_verbose_renderer_shows_source_target_and_action():
    console = Console(record=True, width=160)
    render_cli_symlink_result(
        console,
        summary={"summary": "1 host(s), 1 planned symlink(s)"},
        mutation={
            "created": 1,
            "skipped": 0,
            "removed": 0,
            "errors": 0,
            "dry_run": True,
            "error_messages": [],
            "details": {
                "created": [
                    {"source": "/repo/file", "target": "/home/file", "dry_run": True}
                ],
                "skipped": [],
                "removed": [],
                "backups": [],
                "errors": [],
            },
        },
        verbose=True,
    )
    output = console.export_text()
    assert "would-create" in output
    assert "/repo/file -> /home/file" in output


@pytest.mark.parametrize("force_color", [False, True])
def test_ov22_rich_help_honors_suppress_metavar_and_choices(monkeypatch, force_color):
    monkeypatch.delenv("TERMUX_VERSION", raising=False)
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("PYTHON_COLORS", raising=False)
    monkeypatch.setenv("TERM", "xterm-256color")
    if force_color:
        monkeypatch.setenv("FORCE_COLOR", "1")
    else:
        monkeypatch.delenv("FORCE_COLOR", raising=False)
    parser = RichArgumentParser(prog="demo")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("visible", help="Visible command")
    sub.add_parser("hidden", help=argparse.SUPPRESS)
    parser.add_argument("--mode", choices=("groups", "individual"), metavar="MODE")
    parser.add_argument("--secret", help=argparse.SUPPRESS)
    stream = StringIO()
    parser.print_help(file=stream)
    text = stream.getvalue()
    assert "visible" in text
    assert "hidden" not in text
    assert "==SUPPRESS==" not in text
    assert "--secret" not in text
    assert "--mode MODE" in text
    assert "\x1b[" not in text


def test_ov22_custom_help_disables_formatter_color_locally(monkeypatch):
    """Exercise the 3.14 formatter contract on older Python runtimes too."""
    monkeypatch.delenv("TERMUX_VERSION", raising=False)
    monkeypatch.setenv("FORCE_COLOR", "1")
    parser = RichArgumentParser(prog="demo")
    parser.add_argument("--mode", metavar="MODE")
    original = parser._get_formatter
    calls = []

    class ColoredFormatter:
        def __init__(self):
            self.color = True
            self.base = original()

        def _set_color(self, color):
            self.color = color
            set_base_color = getattr(self.base, "_set_color", None)
            if callable(set_base_color):
                set_base_color(color)
            calls.append(color)

        def _format_action_invocation(self, action):
            if self.color:
                return "\x1b[1;36m--mode\x1b[0m \x1b[1;33mMODE\x1b[0m"
            return self.base._format_action_invocation(action)

    monkeypatch.setattr(parser, "_get_formatter", ColoredFormatter)
    stream = StringIO()
    parser.print_help(file=stream)
    assert calls == [False, False]
    assert stream.getvalue().count("--mode MODE") == 2
    assert "\x1b[" not in stream.getvalue()
    assert parser._get_formatter().color is True
    import os

    assert os.environ["FORCE_COLOR"] == "1"


def test_ov22_plain_termux_help_still_delegates(monkeypatch):
    monkeypatch.setenv("TERMUX_VERSION", "test")
    parser = RichArgumentParser(prog="demo")
    stream = StringIO()
    calls = []
    monkeypatch.setattr(
        argparse.ArgumentParser, "print_help", lambda self, file=None: calls.append(file)
    )
    parser.print_help(file=stream)
    assert calls == [stream]


def test_ov22_host_info_termux_label_is_unique():
    console = Console(record=True, width=120)
    render_host_info(
        console,
        {
            "resolved_host": "alpha",
            "reason": "test",
            "env_override_raw": None,
            "hostname_env_raw": "alpha",
            "hostname_cmd_raw": "alpha",
            "termux_version": "1",
        },
        host_folder=Path("/repo/alpha"),
    )
    assert console.export_text().count("TERMUX_VERSION") == 1
