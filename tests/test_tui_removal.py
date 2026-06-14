
import pytest

from dotcli.cli.parser import build_parser


def test_parser_no_longer_supports_tui():
    bundle = build_parser()
    with pytest.raises(SystemExit):
        bundle.parser.parse_args(["tui"])
