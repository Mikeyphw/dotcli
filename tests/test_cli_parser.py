from dotcli.cli.parser import build_parser, normalize_argv


def test_normalize_argv_rewrites_dash_interactive():
    assert normalize_argv(["--interactive"]) == ["interactive"]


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
