from io import StringIO

from rich.console import Console

from dotcli.cli.runtime import handle_top_level_exception
from dotcli.errors import ValidationError
from dotcli.exit_codes import INTERRUPTED, VALIDATION_ERROR


def make_console():
    stream = StringIO()
    return (
        Console(file=stream, force_terminal=False, color_system=None, width=120),
        stream,
    )


def test_keyboard_interrupt_goes_to_stderr_and_returns_interrupted():
    out, out_stream = make_console()
    err, err_stream = make_console()
    code = handle_top_level_exception(KeyboardInterrupt(), out=out, err=err)
    assert code == INTERRUPTED
    assert out_stream.getvalue() == ""
    assert "Cancelled." in err_stream.getvalue()


def test_eof_error_goes_to_stderr_and_returns_interrupted():
    out, out_stream = make_console()
    err, err_stream = make_console()
    code = handle_top_level_exception(EOFError(), out=out, err=err)
    assert code == INTERRUPTED
    assert out_stream.getvalue() == ""
    assert "Input cancelled." in err_stream.getvalue()


def test_typed_error_goes_to_stderr_and_returns_mapped_code():
    out, out_stream = make_console()
    err, err_stream = make_console()
    code = handle_top_level_exception(ValidationError("bad input"), out=out, err=err)
    assert code == VALIDATION_ERROR
    assert out_stream.getvalue() == ""
    assert "bad input" in err_stream.getvalue()


def test_non_dotcli_exception_is_raised():
    out, _ = make_console()
    err, _ = make_console()
    try:
        handle_top_level_exception(RuntimeError("boom"), out=out, err=err)
    except RuntimeError as exc:
        assert str(exc) == "boom"
    else:
        raise AssertionError("RuntimeError was not re-raised")
