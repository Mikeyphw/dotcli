from pathlib import Path
import sys
"""
Tests for dotcli.__main__ module.
"""

from unittest.mock import MagicMock, patch

import pytest

from dotcli import __main__


class TestMainFunctions:
    def test_run_fzf_single_selection(self):
        options = ["option1", "option2"]
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(stdout="option1\n", returncode=0)
            assert __main__.run_fzf(options, "Test prompt") == "option1"

    def test_run_fzf_no_selection(self):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(stdout="", returncode=0)
            assert __main__.run_fzf(["option1"], "Test prompt") is None

    def test_run_fzf_fzf_not_found(self):
        with patch("subprocess.run", side_effect=FileNotFoundError):
            assert __main__.run_fzf(["option1"], "Test prompt") is None

    def test_run_fzf_multi_selection(self):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(stdout="option1\noption3\n", returncode=0)
            assert __main__.run_fzf_multi(["option1", "option2", "option3"], "Test prompt") == ["option1", "option3"]

    def test_run_fzf_multi_no_selection(self):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(stdout="", returncode=0)
            assert __main__.run_fzf_multi(["option1", "option2"], "Test prompt") == []

    def test_run_fzf_multi_fzf_not_found(self):
        with patch("subprocess.run", side_effect=FileNotFoundError):
            assert __main__.run_fzf_multi(["option1"], "Test prompt") == []

    @patch("dotcli.__main__.run_fzf")
    def test_interactive_menu_generate_command(self, mock_run_fzf):
        mock_run_fzf.side_effect = ["Generate Local State", "Current Host", None]
        assert __main__.interactive_menu() == ["generate"]

    @patch("dotcli.__main__.run_fzf")
    def test_interactive_menu_symlinks_command(self, mock_run_fzf):
        mock_run_fzf.side_effect = ["Manage Symlinks", "Create Symlinks", None]
        assert __main__.interactive_menu() == ["symlinks", "create"]

    @patch("dotcli.__main__.run_fzf", return_value=None)
    def test_interactive_menu_no_selection(self, mock_run_fzf):
        assert __main__.interactive_menu() == ["--help"]

    @patch("dotcli.__main__.run_fzf", return_value=None)
    def test_interactive_menu_fzf_not_available(self, mock_run_fzf):
        assert __main__.interactive_menu() == ["--help"]

    @patch("dotcli.__main__.get_host", return_value="testhost")
    @patch("dotcli.__main__.hosts_file", return_value="/fake/hosts.yaml")
    @patch("dotcli.__main__.Console")
    def test_main_host_info_no_metadata(self, mock_console, mock_hosts_file, mock_get_host):
        with patch("pathlib.Path.exists", return_value=False), patch("sys.argv", ["dotcli", "host-info"]):
            __main__.main()
        assert mock_console.return_value.print.called

    @patch("dotcli.__main__.get_host", return_value="testhost")
    @patch("dotcli.__main__.hosts_file", return_value="/fake/hosts.yaml")
    @patch("dotcli.__main__.Console")
    def test_main_host_info_with_metadata(self, mock_console, mock_hosts_file, mock_get_host):
        with patch("pathlib.Path.exists", return_value=True),              patch("dotcli.__main__.load_yaml_with_legacy_migration", return_value={"testhost": {"os": "linux", "arch": "x64"}}),              patch("sys.argv", ["dotcli", "host-info"]):
            __main__.main()
        assert mock_console.return_value.print.called

    @patch("dotcli.__main__.generate_main")
    def test_main_generate(self, mock_generate_main):
        with patch("sys.argv", ["dotcli", "generate", "--verbose"]):
            __main__.main()
        mock_generate_main.assert_called_once()

    @patch("dotcli.__main__.apply_main")
    def test_main_apply(self, mock_apply_main):
        with patch("sys.argv", ["dotcli", "apply", "--verbose"]):
            __main__.main()
        mock_apply_main.assert_called_once()

    @patch("dotcli.__main__.show_symlinks_info")
    def test_main_symlinks_info(self, mock_show_info):
        with patch("sys.argv", ["dotcli", "symlinks", "info"]):
            __main__.main()
        mock_show_info.assert_called_once()

    @patch("dotcli.__main__.create_symlinks")
    def test_main_symlinks_create(self, mock_create_symlinks):
        with patch("sys.argv", ["dotcli", "symlinks", "create", "--all-hosts", "--verbose"]):
            __main__.main()
        mock_create_symlinks.assert_called_once_with(
            host=None, all_hosts=True, dry_run=False, verbose=True, quiet=False
        )

    def test_main_no_args_interactive(self):
        with patch("sys.argv", ["dotcli"]),              patch("dotcli.__main__.interactive_menu", return_value=["generate"]),              patch("dotcli.__main__.generate_main") as mock_generate_main:
            __main__.main()
        mock_generate_main.assert_called_once()

    @patch("dotcli.__main__.interactive_menu", return_value=["--help"])
    def test_main_no_args_interactive_mocked(self, mock_interactive):
        with patch("sys.argv", ["dotcli"]), patch("dotcli.__main__.RichArgumentParser.print_help") as mock_help:
            __main__.main()
        mock_help.assert_called_once()

    def test_main_invalid_command(self):
        with patch("sys.argv", ["dotcli", "invalid"]), patch("sys.stderr"):
            with pytest.raises(SystemExit):
                __main__.main()


from unittest.mock import patch
from dotcli import __main__ as main_module


def test_generate_help_includes_command(capsys):
    with patch.object(sys, "argv", ["dotcli", "generate", "--help"]):
        with pytest.raises(SystemExit):
            main_module.main()
    captured = capsys.readouterr()
    assert "dotcli generate" in captured.out



@patch("dotcli.__main__.run_fzf")
@patch("dotcli.__main__.plugin_rows", return_value=[{"plugin": "zsh-users/zsh-autosuggestions"}])
def test_interactive_menu_zsh_toggle(mock_plugin_rows, mock_run_fzf):
    mock_run_fzf.side_effect = ["Zsh / Zinit", "Toggle Plugin", "zsh-users/zsh-autosuggestions", "Current Host"]
    assert __main__.interactive_menu() == ["zsh", "plugins", "toggle", "zsh-users/zsh-autosuggestions"]




@patch("dotcli.__main__.render_zsh", return_value={"zshrc": "content"})
def test_main_zsh_render(mock_render):
    with patch("dotcli.__main__.resolve_runtime", return_value={"host": "testhost", "context": "termux-root"}), \
         patch("sys.argv", ["dotcli", "zsh", "render", "--for-host", "testhost"]):
        __main__.main()
    mock_render.assert_called_once_with("testhost", dry_run=False, context="termux-root")


@patch("dotcli.__main__.completion_install", return_value={"status": "installed", "path": Path("/tmp/_dotcli")})
def test_main_zsh_completion_install(mock_install):
    with patch("sys.argv", ["dotcli", "zsh", "completion", "install"]):
        __main__.main()
    mock_install.assert_called_once_with()


def test_main_zsh_completion_candidates(capsys):
    with patch("dotcli.__main__.completion_candidates", return_value=["host", "generate"]) as mock_candidates, \
         patch("sys.argv", ["dotcli", "zsh", "completion", "candidates", "commands"]):
        __main__.main()
    out = capsys.readouterr().out
    assert "host" in out
    mock_candidates.assert_called_once_with("commands", None)


def test_main_host_add_writes_manifests_and_scaffold(tmp_path):
    dotfiles = tmp_path / "dotfiles"
    bin_dir = dotfiles / "bin"
    bin_dir.mkdir(parents=True)
    hosts_yaml = bin_dir / "hosts.yaml"
    hosts_yaml.write_text("{}\n", encoding="utf-8")
    dotclirc_yaml = bin_dir / "dotclirc.yaml"
    dotclirc_yaml.write_text("common: {}\nhosts: {}\n", encoding="utf-8")

    with patch("dotcli.__main__.DOTFILES_DIR", dotfiles), \
         patch("dotcli.__main__.hosts_file", return_value=hosts_yaml), \
         patch("dotcli.__main__.legacy_hosts_files", return_value=[]), \
         patch("dotcli.__main__.config_file", return_value=dotclirc_yaml), \
         patch("dotcli.__main__.legacy_config_files", return_value=[]), \
         patch("sys.argv", ["dotcli", "host", "add", "newhost", "--user", "alice", "--ip", "10.0.0.8", "--home", "/home/alice"]):
        __main__.main()

    hosts_content = hosts_yaml.read_text(encoding="utf-8")
    host_fragment = bin_dir / "dotclirc" / "hosts" / "newhost.yaml"
    config_content = host_fragment.read_text(encoding="utf-8")
    assert "newhost:" in hosts_content
    assert "user: alice" in hosts_content
    assert "sourcing/20-host-shell.zsh" in config_content
    assert (dotfiles / "newhost" / "home_sourcing" / "aliases.sh").exists()
    assert (dotfiles / "newhost" / "sourcing" / "20-host-shell.zsh").exists()


def test_main_host_add_duplicate_requires_update(tmp_path):
    dotfiles = tmp_path / "dotfiles"
    bin_dir = dotfiles / "bin"
    bin_dir.mkdir(parents=True)
    hosts_yaml = bin_dir / "hosts.yaml"
    hosts_yaml.write_text(
        "newhost:\n  enabled: true\n  user: alice\n  ip: 10.0.0.8\n  port: 22\n  home: /home/alice\n",
        encoding="utf-8",
    )
    dotclirc_yaml = bin_dir / "dotclirc.yaml"
    dotclirc_yaml.write_text("common: {}\nhosts: {}\n", encoding="utf-8")

    with patch("dotcli.__main__.DOTFILES_DIR", dotfiles), \
         patch("dotcli.__main__.hosts_file", return_value=hosts_yaml), \
         patch("dotcli.__main__.legacy_hosts_files", return_value=[]), \
         patch("dotcli.__main__.config_file", return_value=dotclirc_yaml), \
         patch("dotcli.__main__.legacy_config_files", return_value=[]), \
         patch("sys.argv", ["dotcli", "host", "add", "newhost", "--user", "alice", "--ip", "10.0.0.8", "--home", "/home/alice"]):
        with pytest.raises(SystemExit):
            __main__.main()


def test_main_host_add_dry_run_does_not_mutate(tmp_path):
    dotfiles = tmp_path / "dotfiles"
    bin_dir = dotfiles / "bin"
    bin_dir.mkdir(parents=True)
    hosts_yaml = bin_dir / "hosts.yaml"
    hosts_yaml.write_text("{}\n", encoding="utf-8")
    dotclirc_yaml = bin_dir / "dotclirc.yaml"
    dotclirc_yaml.write_text("common: {}\nhosts: {}\n", encoding="utf-8")

    with patch("dotcli.__main__.DOTFILES_DIR", dotfiles), \
         patch("dotcli.__main__.hosts_file", return_value=hosts_yaml), \
         patch("dotcli.__main__.legacy_hosts_files", return_value=[]), \
         patch("dotcli.__main__.config_file", return_value=dotclirc_yaml), \
         patch("dotcli.__main__.legacy_config_files", return_value=[]), \
         patch("sys.argv", ["dotcli", "host", "add", "newhost", "--user", "alice", "--ip", "10.0.0.8", "--home", "/home/alice", "--dry-run"]):
        __main__.main()

    assert hosts_yaml.read_text(encoding="utf-8") == "{}\n"
    assert not (bin_dir / "dotclirc" / "hosts" / "newhost.yaml").exists()
    assert not (dotfiles / "newhost").exists()


def test_main_zsh_plugins_defaults_to_list(capsys):
    with patch("dotcli.__main__.plugin_rows", return_value=[{"group": "core", "plugin": "zsh-users/zsh-autosuggestions", "enabled": True, "phase": "post_zinit", "active_for_host": True}]), \
         patch("sys.argv", ["dotcli", "zsh", "plugins"]):
        __main__.main()
    out = capsys.readouterr().out
    assert "Zsh Plugins" in out


def test_main_zsh_groups_defaults_to_list(capsys):
    with patch("dotcli.__main__.group_rows", return_value=[{"group": "core", "enabled": True, "phase": "post_zinit", "plugin_count": 1, "active_for_host": True}]), \
         patch("sys.argv", ["dotcli", "zsh", "groups"]):
        __main__.main()
    out = capsys.readouterr().out
    assert "core" in out


def test_main_zsh_zinit_why(capsys):
    with patch("dotcli.__main__.zinit_why", return_value={"plugin": "zsh-users/zsh-autosuggestions", "group": "core"}) as mock_why, \
         patch("sys.argv", ["dotcli", "zsh", "zinit", "why", "zsh-users/zsh-autosuggestions"]):
        __main__.main()
    out = capsys.readouterr().out
    assert "zsh-users/zsh-autosuggestions" in out
    mock_why.assert_called_once()


def test_main_zsh_files(capsys):
    with patch("dotcli.__main__.zsh_files", return_value=[{"phase": "pre_zinit", "category": "sourcing", "logical_name": "sourcing/exports.sh", "target": "/tmp/.exports", "exists": False}]), \
         patch("sys.argv", ["dotcli", "zsh", "files"]):
        __main__.main()
    out = capsys.readouterr().out
    assert "sourcing/exports.sh" in out


def test_main_zsh_trace_alias(capsys):
    with patch("dotcli.__main__.startup_trace", return_value=[{"index": 1, "phase": "pre_init", "category": "sourcing", "logical_name": "sourcing/exports.sh", "group": ""}]) as mock_trace, \
         patch("sys.argv", ["dotcli", "zsh", "trace"]):
        __main__.main()
    out = capsys.readouterr().out
    assert "Zsh Trace" in out
    mock_trace.assert_called_once()


def test_main_zsh_unused(capsys):
    with patch("dotcli.__main__.zsh_unused", return_value=[{"kind": "plugin", "name": "junegunn/fzf", "phase": "completion", "group": "misc", "reason": "plugin disabled"}]) as mock_unused, \
         patch("sys.argv", ["dotcli", "zsh", "unused"]):
        __main__.main()
    out = capsys.readouterr().out
    assert "junegunn/fzf" in out
    mock_unused.assert_called_once()



def test_interactive_menu_zsh_group_add_input():
    with patch("dotcli.__main__.run_fzf") as mock_run_fzf, patch("builtins.input", return_value="new-group"):
        mock_run_fzf.side_effect = ["Zsh / Zinit", "Add Group"]
        assert __main__.interactive_menu() == ["zsh", "groups", "add", "new-group"]


def test_interactive_menu_zsh_group_rename():
    with patch("dotcli.__main__.run_fzf") as mock_run_fzf,          patch("dotcli.__main__.group_rows", return_value=[{"group": "core"}]),          patch("builtins.input", return_value="renamed"):
        mock_run_fzf.side_effect = ["Zsh / Zinit", "Rename Group", "core"]
        assert __main__.interactive_menu() == ["zsh", "groups", "rename", "core", "renamed"]


def test_interactive_menu_zsh_plugin_add():
    with patch("dotcli.__main__.run_fzf") as mock_run_fzf,          patch("dotcli.__main__.group_rows", return_value=[{"group": "core"}]),          patch("builtins.input", return_value="zsh-users/zsh-autosuggestions"):
        mock_run_fzf.side_effect = ["Zsh / Zinit", "Add Plugin", "core"]
        assert __main__.interactive_menu() == [
            "zsh",
            "plugins",
            "add",
            "zsh-users/zsh-autosuggestions",
            "-g",
            "core",
        ]


def test_interactive_menu_zsh_plugin_checklist():
    with patch("dotcli.__main__.run_fzf") as mock_run_fzf, \
         patch("dotcli.__main__.run_fzf_multi", return_value=["[on] zsh-users/zsh-autosuggestions (active)", "[off] Aloxaf/fzf-tab (inactive)"]), \
         patch("dotcli.__main__.completion_candidates", return_value=["user"]), \
         patch("dotcli.__main__.plugin_rows", return_value=[{"plugin": "zsh-users/zsh-autosuggestions", "enabled": True, "active_for_host": True}, {"plugin": "Aloxaf/fzf-tab", "enabled": False, "active_for_host": False}]):
        mock_run_fzf.side_effect = ["Zsh / Zinit", "Checklist Toggle Plugins", "Current Host", "Default Context"]
        assert __main__.interactive_menu() == ["zsh", "plugins", "checklist", "zsh-users/zsh-autosuggestions", "Aloxaf/fzf-tab"]


def test_interactive_menu_zsh_group_checklist():
    with patch("dotcli.__main__.run_fzf") as mock_run_fzf, \
         patch("dotcli.__main__.run_fzf_multi", return_value=["[on] core (active)"]), \
         patch("dotcli.__main__.completion_candidates", return_value=["user"]), \
         patch("dotcli.__main__.group_rows", return_value=[{"group": "core", "enabled": True, "active_for_host": True}]):
        mock_run_fzf.side_effect = ["Zsh / Zinit", "Checklist Toggle Groups", "Current Host", "Default Context"]
        assert __main__.interactive_menu() == ["zsh", "groups", "checklist", "core"]


def test_main_zsh_plugins_toggle_pattern(capsys):
    with patch("dotcli.__main__.set_plugins_enabled_by_pattern", return_value=[{"plugin": "zsh-users/zsh-autosuggestions", "group": "core"}]) as mock_bulk, \
         patch("dotcli.__main__.render_zsh", return_value={"current.zsh": ""}) as mock_render, \
         patch("sys.argv", ["dotcli", "zsh", "plugins", "toggle", "--pattern", "zsh-users/*"]):
        __main__.main()
    out = capsys.readouterr().out
    assert "Updated plugins" in out
    mock_bulk.assert_called_once()
    mock_render.assert_called_once()


def test_main_zsh_plugins_add_interactive(capsys):
    with patch("dotcli.__main__.run_fzf", return_value="core"), \
         patch("builtins.input", return_value="zsh-users/zsh-autosuggestions"), \
         patch("dotcli.__main__.add_plugin", return_value={"plugin": "zsh-users/zsh-autosuggestions", "group": "core"}) as mock_add, \
         patch("dotcli.__main__.render_zsh", return_value={"current.zsh": ""}), \
         patch("dotcli.__main__.group_rows", return_value=[{"group": "core"}]), \
         patch("sys.argv", ["dotcli", "zsh", "plugins", "add", "--interactive"]):
        __main__.main()
    out = capsys.readouterr().out
    assert "Added plugin" in out
    mock_add.assert_called_once()


def test_main_zsh_plugins_add_without_name_prompts(capsys):
    with patch("dotcli.__main__._resolve_cli_runtime", return_value={"host": "testhost", "context": "user"}), \
         patch("dotcli.__main__.run_fzf", return_value="core"), \
         patch("builtins.input", return_value="zsh-users/zsh-autosuggestions"), \
         patch("dotcli.__main__.add_plugin", return_value={"plugin": "zsh-users/zsh-autosuggestions", "group": "core"}) as mock_add, \
         patch("dotcli.__main__.render_zsh", return_value={"current.zsh": ""}), \
         patch("dotcli.__main__.group_rows", return_value=[{"group": "core"}]), \
         patch("sys.argv", ["dotcli", "zsh", "plugins", "add"]):
        __main__.main()
    out = capsys.readouterr().out
    assert "Added plugin" in out
    mock_add.assert_called_once_with(
        "zsh-users/zsh-autosuggestions",
        group="core",
        phase=None,
        host="testhost",
        order=None,
        before=None,
        after=None,
    )


def test_main_zsh_groups_add_interactive(capsys):
    with patch("builtins.input", return_value="new-group"), \
         patch("dotcli.__main__.add_group", return_value={"group": "new-group"}) as mock_add, \
         patch("dotcli.__main__.render_zsh", return_value={"current.zsh": ""}), \
         patch("sys.argv", ["dotcli", "zsh", "groups", "add", "--interactive"]):
        __main__.main()
    out = capsys.readouterr().out
    assert "Added group" in out
    mock_add.assert_called_once()


def test_main_zsh_groups_add_without_name_prompts(capsys):
    with patch("dotcli.__main__._resolve_cli_runtime", return_value={"host": "testhost", "context": "user"}), \
         patch("builtins.input", return_value="new-group"), \
         patch("dotcli.__main__.add_group", return_value={"group": "new-group"}) as mock_add, \
         patch("dotcli.__main__.render_zsh", return_value={"current.zsh": ""}), \
         patch("sys.argv", ["dotcli", "zsh", "groups", "add"]):
        __main__.main()
    out = capsys.readouterr().out
    assert "Added group" in out
    mock_add.assert_called_once_with("new-group", phase=None, description=None, order=None)


def test_rich_parser_help_output(capsys, monkeypatch):
    parser = __main__.RichArgumentParser(prog="dotcli", description="Dotfile Build System CLI")
    parser.add_argument("--verbose", action="store_true", help="Verbose output")
    subparsers = parser.add_subparsers(dest="command", help="Commands")
    subparsers.add_parser("zsh", help="Zsh helpers")
    monkeypatch.setattr(parser, "_should_use_plain_help", lambda file=None: False)
    parser.print_help()
    out = capsys.readouterr().out
    assert "Usage" in out
    assert "Options" in out
    assert "Subcommands" in out


def test_rich_parser_help_falls_back_to_plain_on_termux(capsys, monkeypatch):
    parser = __main__.RichArgumentParser(prog="dotcli", description="Dotfile Build System CLI")
    parser.add_argument("--verbose", action="store_true", help="Verbose output")
    subparsers = parser.add_subparsers(dest="command", help="Commands")
    subparsers.add_parser("bin", help="Binary helpers")
    monkeypatch.setenv("TERMUX_VERSION", "0.119.0")
    parser.print_help()
    out = capsys.readouterr().out
    assert "usage: dotcli" in out
    assert "Subcommands" not in out


def test_bin_add_without_name_cancels_cleanly_when_stdin_unavailable(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["dotcli", "bin", "add"])
    __main__.main()
    out = capsys.readouterr().out
    assert "Binary add cancelled" in out


def test_main_bin_add_opens_editor(monkeypatch, capsys):
    with patch("dotcli.__main__.add_binary", return_value={"name": "hello", "path": Path("/tmp/hello"), "completion_path": None}) as mock_add, \
         patch("dotcli.__main__._open_in_editor") as mock_open, \
         patch("sys.argv", ["dotcli", "bin", "add", "hello"]):
        __main__.main()
    out = capsys.readouterr().out
    assert "Added binary" in out
    mock_add.assert_called_once()
    mock_open.assert_called_once_with(Path("/tmp/hello"))


def test_main_completion_add_opens_editor(monkeypatch, capsys):
    with patch("dotcli.__main__.add_completion", return_value={"name": "hello_completion", "path": Path("/tmp/_hello")}) as mock_add, \
         patch("dotcli.__main__._open_in_editor") as mock_open, \
         patch("sys.argv", ["dotcli", "completion", "add", "hello_completion", "--target-name", "hello"]):
        __main__.main()
    out = capsys.readouterr().out
    assert "Added completion" in out
    mock_add.assert_called_once()
    mock_open.assert_called_once_with(Path("/tmp/_hello"))


def test_main_alias_add_uses_focused_editor(capsys):
    with patch("dotcli.__main__._resolve_cli_runtime", return_value={"host": "termux", "context": "user"}), \
         patch("dotcli.__main__.add_shell_asset", return_value={"name": "ll", "key": "ll"}) as mock_add, \
         patch("dotcli.__main__._edit_shell_asset_entry", return_value={"name": "ll", "key": "ll"}) as mock_edit, \
         patch("dotcli.__main__.render_zsh"), \
         patch("sys.argv", ["dotcli", "alias", "add", "ll", "--value", "'ls -l'"]):
        __main__.main()
    out = capsys.readouterr().out
    assert "Added alias" in out
    mock_add.assert_called_once()
    mock_edit.assert_called_once_with("alias", "ll")


def test_main_zsh_completion_doctor(capsys):
    with patch("dotcli.__main__.completion_doctor", return_value=["missing compinit"]) as mock_doctor,          patch("sys.argv", ["dotcli", "zsh", "completion", "doctor", "--for-host", "testhost"]):
        __main__.main()
    out = capsys.readouterr().out
    assert "missing compinit" in out
    mock_doctor.assert_called_once_with("testhost")


def test_main_bin_list_excludes_completion_assets_by_default(capsys):
    rows = [
        {"name": "hello", "scope": "common", "host": "", "enabled": True, "language": "bash", "completion_status": "matched"},
    ]
    with patch("dotcli.__main__.resolve_runtime", return_value={"host": "termux", "context": "user"}), \
         patch("dotcli.__main__.binary_rows", return_value=rows) as mock_rows, \
         patch("sys.argv", ["dotcli", "bin", "list"]):
        __main__.main()
    out = capsys.readouterr().out
    assert "hello" in out
    mock_rows.assert_called_once_with(scope=None, host="termux", unmanaged=False, include_completion_assets=False)


def test_main_tool_list_defaults_to_current_runtime(capsys):
    with patch("dotcli.__main__.resolve_runtime", return_value={"host": "termux", "context": "termux-root"}), \
         patch("dotcli.__main__.tool_rows", return_value=[{"name": "mise", "enabled": True, "phase": "post_init", "order": 10, "available": True, "active_for_host": True}]) as mock_rows, \
         patch("sys.argv", ["dotcli", "tool", "list"]):
        __main__.main()
    out = capsys.readouterr().out
    assert "mise" in out
    mock_rows.assert_called_once_with("termux", "termux-root")


def test_main_tool_add_without_name_prompts_and_succeeds(capsys):
    with patch("builtins.input", return_value="direnv2"), \
         patch("dotcli.__main__.add_tool", return_value={"name": "direnv2"}) as mock_add, \
         patch("sys.argv", ["dotcli", "tool", "add"]):
        __main__.main()
    out = capsys.readouterr().out
    assert "Added tool" in out
    mock_add.assert_called_once_with("direnv2")


def test_main_tool_add_existing_tool_shows_friendly_error(capsys):
    with patch("builtins.input", return_value="direnv"), \
         patch("dotcli.__main__.add_tool", side_effect=ValueError("Tool 'direnv' already exists")), \
         patch("sys.argv", ["dotcli", "tool", "add"]):
        with pytest.raises(SystemExit) as exc:
            __main__.main()
    out = capsys.readouterr().out
    assert exc.value.code == 1
    assert "already exists" in out


def test_main_tool_remove_without_name_selects_interactively(capsys):
    with patch("dotcli.__main__.tool_rows", return_value=[{"name": "mise"}]), \
         patch("dotcli.__main__.run_fzf", return_value="mise"), \
         patch("dotcli.__main__.remove_tool", return_value={"name": "mise"}) as mock_remove, \
         patch("sys.argv", ["dotcli", "tool", "remove"]):
        __main__.main()
    out = capsys.readouterr().out
    assert "Removed tool" in out
    mock_remove.assert_called_once_with("mise")


def test_main_bin_add_without_name_prompts(capsys):
    with patch("builtins.input", return_value="hello"), \
         patch("dotcli.__main__.run_fzf", return_value="<none>"), \
         patch("dotcli.__main__.add_binary", return_value={"name": "hello", "path": Path("/tmp/hello"), "completion_path": None}) as mock_add, \
         patch("dotcli.__main__._open_in_editor"), \
         patch("sys.argv", ["dotcli", "bin", "add"]):
        __main__.main()
    out = capsys.readouterr().out
    assert "Added binary" in out
    mock_add.assert_called_once()


@patch("dotcli.__main__.run_fzf")
def test_interactive_menu_bin_backup(mock_run_fzf):
    mock_run_fzf.side_effect = ["Manage Binaries", "Backup Binary", "hello"]
    with patch("dotcli.__main__.binary_names", return_value=["hello"]):
        assert __main__.interactive_menu() == ["bin", "backup", "hello"]
