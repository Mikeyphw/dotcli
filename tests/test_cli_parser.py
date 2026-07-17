from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from dotcli.cli.dispatch import handle_config_command
from dotcli.cli.parser import build_parser, normalize_argv


def test_normalize_argv_preserves_arguments():
    assert normalize_argv(["--interactive"]) == ["--interactive"]


def test_build_parser_exposes_dispatch_parsers():
    bundle = build_parser()
    assert bundle.host_parser.prog.endswith(" host")
    assert bundle.symlinks_parser.prog.endswith(" symlinks")
    assert bundle.rsync_parser.prog.endswith(" rsync")
    assert bundle.git_parser.prog.endswith(" git")
    assert bundle.bin_parser.prog.endswith(" bin")
    assert bundle.completion_parser.prog.endswith(" completion")
    assert bundle.tool_parser.prog.endswith(" tool")
    assert bundle.zsh_parser.prog.endswith(" zsh")



def test_build_parser_includes_shell_asset_parsers():
    bundle = build_parser()
    assert bundle.alias_parser is not None
    assert bundle.env_parser is not None
    assert bundle.function_parser is not None


def test_build_parser_no_longer_supports_interactive_selector():
    bundle = build_parser()
    with pytest.raises(SystemExit):
        bundle.parser.parse_args(["interactive"])


def test_git_push_parser_accepts_message_and_repeatable_hosts():
    bundle = build_parser()
    args = bundle.parser.parse_args(["git", "push", "-m", "ship it", "-H", "termux", "-H", "newhost"])
    assert args.command == "git"
    assert args.git_command == "push"
    assert args.message == "ship it"
    assert args.hosts == ["termux", "newhost"]


def test_config_split_parser_exposes_force_flag():
    bundle = build_parser()
    args = bundle.parser.parse_args(["config", "split-dotclirc", "--force"])
    assert args.command == "config"
    assert args.config_command == "split-dotclirc"
    assert args.force is True


def test_prune_parser_accepts_optional_dotfiles_dir():
    bundle = build_parser()
    args = bundle.parser.parse_args(["prune", "./dotfiles", "--quiet"])
    assert args.command == "prune"
    assert args.dotfiles_dir == "./dotfiles"
    assert args.quiet is True


def test_handle_config_command_passes_force_through(monkeypatch):
    calls = []

    def fake_split_dotclirc(*, force, path, legacy_paths):
        calls.append((force, path, legacy_paths))
        return {"fragments_dir": path.with_suffix(""), "written": [], "host_count": 0, "legacy_path": path}

    monkeypatch.setattr("dotcli.cli.dispatch.split_dotclirc", fake_split_dotclirc)
    monkeypatch.setattr("dotcli.cli.dispatch.config_file", lambda: "/tmp/dotclirc.yaml")
    monkeypatch.setattr("dotcli.cli.dispatch.legacy_config_files", lambda: [])

    args = SimpleNamespace(config_command="split-dotclirc", force=True)
    handle_config_command(args, console=Mock(), parser=Mock())

    assert calls == [(True, Path("/tmp/dotclirc.yaml"), [])]
