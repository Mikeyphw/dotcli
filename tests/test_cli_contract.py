from unittest.mock import patch

import pytest

from dotcli import __main__
from dotcli.errors import ExternalServiceError, NotFoundError, ValidationError
from dotcli.exit_codes import EXTERNAL_SERVICE_ERROR, NOT_FOUND, SUCCESS, VALIDATION_ERROR


def test_no_args_shows_help_and_is_not_interactive() -> None:
    parser = __main__._bindings.build_parser().parser
    with patch("sys.argv", ["dotcli"]),          patch("dotcli.cli.bindings.normalize_argv", return_value=[]),          patch.object(parser, "print_help") as mock_help,          patch("dotcli.cli.bindings.build_parser", return_value=type("Bundle", (), {"parser": parser})()),          patch("dotcli.cli.bindings.interactive_menu") as mock_interactive:
        exit_code = __main__.main()

    assert exit_code in (None, SUCCESS)
    mock_help.assert_called_once()
    mock_interactive.assert_not_called()


def test_interactive_mode_is_explicit_opt_in() -> None:
    parser_bundle = __main__._bindings.build_parser()
    with patch("dotcli.cli.bindings.normalize_argv", return_value=["interactive"]),          patch("dotcli.cli.bindings.interactive_menu", return_value=["generate"]) as mock_interactive,          patch("dotcli.cli.bindings.generate_main", return_value=SUCCESS) as mock_generate:
        exit_code = __main__._cli_main_impl(bindings=__main__._bindings)

    assert exit_code in (None, SUCCESS)
    mock_interactive.assert_called_once()
    mock_generate.assert_called_once()


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (ValidationError("bad input"), VALIDATION_ERROR),
        (NotFoundError("missing file"), NOT_FOUND),
        (ExternalServiceError("subprocess failed"), EXTERNAL_SERVICE_ERROR),
    ],
)
def test_typed_errors_map_to_stable_exit_codes(error, expected, capsys):
    with patch("dotcli.__main__._main_impl", side_effect=error):
        exit_code = __main__.main()

    captured = capsys.readouterr()
    assert exit_code == expected
    assert str(error) in captured.err
    assert captured.out == ""
