
from types import SimpleNamespace

from dotcli.cli.dispatch import handle_web_command
from dotcli.cli.parser import build_parser
from dotcli.cli.ops import dispatch_ops_command


def test_build_parser_includes_web_command():
    bundle = build_parser()
    args = bundle.parser.parse_args(["web", "--host", "0.0.0.0", "--port", "9000", "--reload"])
    assert args.command == "web"
    assert args.host == "0.0.0.0"
    assert args.port == 9000
    assert args.reload is True


def test_handle_web_command_passes_options_through():
    calls = []

    def fake_run_web_server(**kwargs):
        calls.append(kwargs)
        return 7

    result = handle_web_command(
        SimpleNamespace(host="127.0.0.1", port=8080, reload=True),
        run_web_server_fn=fake_run_web_server,
    )

    assert result == 7
    assert calls == [{"host": "127.0.0.1", "port": 8080, "reload": True}]


def test_dispatch_ops_routes_web_command():
    result = dispatch_ops_command(
        SimpleNamespace(command="web", host="127.0.0.1", port=8080, reload=False),
        parser_bundle=SimpleNamespace(),
        run_web_server_fn=lambda **kwargs: 3,
        rsync_sync_main_fn=None,
        rsync_exec_main_fn=None,
        git_push_main_fn=None,
        git_pull_main_fn=None,
        git_status_main_fn=None,
        resolve_conflicts_main_fn=None,
    )

    assert result == 3
