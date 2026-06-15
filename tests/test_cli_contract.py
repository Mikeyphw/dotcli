from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from dotcli.cli.dispatch import handle_config_command
from dotcli.cli.parser import build_parser


def test_no_args_shows_help_and_is_not_interactive() -> None:
    parser = build_parser().parser
    with patch("sys.argv", ["dotcli"]), patch(
        "dotcli.cli.bindings.normalize_argv", return_value=[]
    ), patch.object(parser, "print_help") as mock_help, patch(
        "dotcli.cli.bindings.build_parser", return_value=type("Bundle", (), {"parser": parser})()
    ):
        from dotcli import __main__

        exit_code = __main__.main()

    assert exit_code in (None, 0)
    mock_help.assert_called_once()


def test_interactive_mode_is_removed_from_parser() -> None:
    bundle = build_parser()
    with pytest.raises(SystemExit):
        bundle.parser.parse_args(["interactive"])


def test_config_split_parser_exposes_force_flag() -> None:
    bundle = build_parser()
    args = bundle.parser.parse_args(["config", "split-dotclirc", "--force"])
    assert args.command == "config"
    assert args.config_command == "split-dotclirc"
    assert args.force is True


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
