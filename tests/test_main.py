"""Tests for the thin dotcli executable entrypoint."""

from unittest.mock import patch

from dotcli import __main__
from dotcli.errors import ValidationError
from dotcli.exit_codes import SUCCESS, VALIDATION_ERROR


def test_main_delegates_to_cli_entrypoint() -> None:
    with patch("dotcli.__main__._main_impl", return_value=SUCCESS) as mock_main_impl:
        assert __main__.main() == SUCCESS
    mock_main_impl.assert_called_once_with()


def test_main_maps_typed_errors_to_stable_exit_codes(capsys) -> None:
    with patch("dotcli.__main__._main_impl", side_effect=ValidationError("bad input")):
        exit_code = __main__.main()

    captured = capsys.readouterr()
    assert exit_code == VALIDATION_ERROR
    assert captured.out == ""
    assert "bad input" in captured.err


def test_dispatch_parsed_args_uses_cli_bindings_module() -> None:
    parser_bundle = object()
    console = object()
    args = object()

    with patch("dotcli.__main__._cli_dispatch_parsed_args", return_value=SUCCESS) as mock_dispatch:
        exit_code = __main__._dispatch_parsed_args(args, parser_bundle=parser_bundle, console=console)

    assert exit_code == SUCCESS
    _, kwargs = mock_dispatch.call_args
    assert kwargs["bindings"].__name__ == "dotcli.cli.bindings"


def test_main_impl_uses_cli_bindings_module() -> None:
    with patch("dotcli.__main__._cli_main_impl", return_value=SUCCESS) as mock_main_impl:
        exit_code = __main__._main_impl()

    assert exit_code == SUCCESS
    _, kwargs = mock_main_impl.call_args
    assert kwargs["bindings"].__name__ == "dotcli.cli.bindings"
