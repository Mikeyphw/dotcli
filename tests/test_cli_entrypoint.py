from unittest.mock import patch

from dotcli.cli import bindings
from dotcli.cli.entrypoint import main_impl
from dotcli.exit_codes import SUCCESS


def test_main_impl_shows_help_when_no_args() -> None:
    parser_bundle = bindings.build_parser()
    with patch("dotcli.cli.bindings.build_parser", return_value=parser_bundle),          patch("dotcli.cli.bindings.normalize_argv", return_value=[]),          patch.object(parser_bundle.parser, "print_help") as mock_help:
        assert main_impl(bindings=bindings) in (None, SUCCESS)
    mock_help.assert_called_once()


def test_main_impl_interactive_is_opt_in() -> None:
    with patch("dotcli.cli.bindings.normalize_argv", return_value=["interactive"]),          patch("dotcli.cli.bindings.interactive_menu", return_value=["generate"]) as mock_interactive,          patch("dotcli.cli.bindings.generate_main", return_value=SUCCESS) as mock_generate:
        assert main_impl(bindings=bindings) in (None, SUCCESS)
    mock_interactive.assert_called_once()
    mock_generate.assert_called_once()


def test_completion_dispatch_has_required_interaction_bindings() -> None:
    with patch("dotcli.cli.bindings.normalize_argv", return_value=["completion", "list"]),          patch("dotcli.cli.bindings.dispatch_completion_command", return_value=SUCCESS) as mock_dispatch:
        assert main_impl(bindings=bindings) == SUCCESS
    mock_dispatch.assert_called_once()
