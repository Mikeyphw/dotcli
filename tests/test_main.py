"""
Tests for dotcli.__main__ module.
"""

import argparse
import sys
from unittest.mock import MagicMock, patch

import pytest

from dotcli import __main__


class TestMainFunctions:
    """Test cases for main CLI functions."""

    def test_run_fzf_single_selection(self):
        """Test run_fzf with single selection."""
        options = ["option1", "option2"]
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(stdout="option1\n", returncode=0)
            result = __main__.run_fzf(options, "Test prompt")
            assert result == "option1"

    def test_run_fzf_no_selection(self):
        """Test run_fzf with no selection."""
        options = ["option1", "option2"]
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(stdout="", returncode=0)
            result = __main__.run_fzf(options, "Test prompt")
            assert result is None

    def test_run_fzf_fzf_not_found(self):
        """Test run_fzf when fzf is not found."""
        options = ["option1", "option2"]
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = FileNotFoundError
            result = __main__.run_fzf(options, "Test prompt")
            assert result is None

    def test_run_fzf_multi_selection(self):
        """Test run_fzf_multi with multi selection."""
        options = ["option1", "option2", "option3"]
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(stdout="option1\noption3\n", returncode=0)
            result = __main__.run_fzf_multi(options, "Test prompt")
            assert result == ["option1", "option3"]

    def test_run_fzf_multi_no_selection(self):
        """Test run_fzf_multi with no selection."""
        options = ["option1", "option2"]
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(stdout="", returncode=0)
            result = __main__.run_fzf_multi(options, "Test prompt")
            assert result == []

    def test_run_fzf_multi_fzf_not_found(self):
        """Test run_fzf_multi when fzf is not found."""
        options = ["option1", "option2"]
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = FileNotFoundError
            result = __main__.run_fzf_multi(options, "Test prompt")
            assert result == []

    @patch("dotcli.__main__.run_fzf")
    def test_interactive_menu_build_command(self, mock_run_fzf):
        """Test interactive_menu selecting build command."""
        mock_run_fzf.side_effect = ["Build Dotfiles", "Run Build Process", None]
        result = __main__.interactive_menu()
        assert result == ["build", "run"]

    @patch("dotcli.__main__.run_fzf")
    def test_interactive_menu_symlinks_command(self, mock_run_fzf):
        """Test interactive_menu selecting symlinks command."""
        mock_run_fzf.side_effect = ["Manage Symlinks", "Create Symlinks", None]
        result = __main__.interactive_menu()
        assert result == ["symlinks", "create"]

    @patch("dotcli.__main__.run_fzf")
    def test_interactive_menu_no_selection(self, mock_run_fzf):
        """Test interactive_menu with no selection."""
        mock_run_fzf.return_value = None
        result = __main__.interactive_menu()
        assert result == ["--help"]

    @patch("dotcli.__main__.run_fzf")
    def test_interactive_menu_fzf_not_available(self, mock_run_fzf):
        """Test interactive_menu when fzf is not available."""
        mock_run_fzf.side_effect = FileNotFoundError
        result = __main__.interactive_menu()
        assert result == ["--help"]

    @patch("dotcli.__main__.get_host")
    @patch("dotcli.__main__.DOTFILES_DIR", "/fake/dotfiles")
    @patch("dotcli.__main__.hosts_json")
    @patch("pathlib.Path.exists")
    def test_main_host_info_no_metadata(self, mock_exists, mock_hosts_json, mock_dotfiles, mock_get_host):
        """Test main host-info command with no metadata."""
        mock_exists.return_value = False
        mock_hosts_json.return_value = "/fake/hosts.json"
        mock_get_host.return_value = "testhost"

        with patch("sys.argv", ["dotcli", "host-info"]), \
             patch("dotcli.__main__.Console") as mock_console:

            __main__.main()

            # Check that table was printed
            assert mock_console.return_value.print.called

    @patch("dotcli.__main__.get_host")
    @patch("dotcli.__main__.DOTFILES_DIR", "/fake/dotfiles")
    @patch("dotcli.__main__.hosts_json")
    @patch("pathlib.Path.exists")
    @patch("builtins.open", new_callable=MagicMock)
    def test_main_host_info_with_metadata(self, mock_file, mock_exists, mock_hosts_json, mock_dotfiles, mock_get_host):
        """Test main host-info command with metadata."""
        mock_exists.return_value = True
        mock_hosts_json.return_value = "/fake/hosts.json"
        mock_get_host.return_value = "testhost"

        # Mock json.load to return metadata
        mock_json_load = MagicMock(return_value={"testhost": {"os": "linux", "arch": "x64"}})
        with patch("json.load", mock_json_load), \
             patch("sys.argv", ["dotcli", "host-info"]), \
             patch("dotcli.__main__.Console") as mock_console:

            __main__.main()

            # Check that table was printed
            assert mock_console.return_value.print.called

    @patch("dotcli.__main__.config_file")
    @patch("pathlib.Path.exists")
    def test_main_build_info_no_config(self, mock_exists, mock_config_file):
        """Test main build info command with no config file."""
        mock_exists.return_value = False
        mock_config_file.return_value = "/fake/config.json"

        with patch("sys.argv", ["dotcli", "build", "info"]), \
             patch("dotcli.__main__.Console") as mock_console:

            __main__.main()

            # Check that error message was printed
            assert mock_console.return_value.print.called

    @patch("dotcli.__main__.config_file")
    @patch("pathlib.Path.exists")
    @patch("builtins.open", new_callable=MagicMock)
    @patch("dotcli.__main__.get_host")
    def test_main_build_info_with_config(self, mock_get_host, mock_file, mock_exists, mock_config_file):
        """Test main build info command with config file."""
        mock_exists.return_value = True
        mock_config_file.return_value = "/fake/config.json"
        mock_get_host.return_value = "testhost"

        # Mock json.load to return config data
        mock_json_load = MagicMock(return_value={
            "common": {"file1.txt": ".target1"},
            "hosts": {"testhost": {"files": {"file2.txt": ".target2"}}}
        })
        with patch("json.load", mock_json_load), \
             patch("sys.argv", ["dotcli", "build", "info"]), \
             patch("dotcli.__main__.Console") as mock_console:

            __main__.main()

            # Check that tables were printed
            assert mock_console.return_value.print.called

    @patch("dotcli.__main__.build_main")
    def test_main_build_run(self, mock_build_main):
        """Test main build run command."""
        with patch("sys.argv", ["dotcli", "build", "run", "--verbose"]):
            __main__.main()
            mock_build_main.assert_called_once()

    @patch("dotcli.__main__.show_symlinks_info")
    def test_main_symlinks_info(self, mock_show_info):
        """Test main symlinks info command."""
        with patch("sys.argv", ["dotcli", "symlinks", "info"]):
            __main__.main()
            mock_show_info.assert_called_once()

    @patch("dotcli.__main__.create_symlinks")
    def test_main_symlinks_create(self, mock_create_symlinks):
        """Test main symlinks create command."""
        with patch("sys.argv", ["dotcli", "symlinks", "create", "--all", "--verbose"]):
            __main__.main()
            mock_create_symlinks.assert_called_once_with(
                host=None, all_hosts=True, dry_run=False, verbose=True, quiet=False
            )

    def test_main_no_args_interactive(self):
        """Test main with no args uses interactive menu."""
        with patch("sys.argv", ["dotcli"]), \
             patch("dotcli.__main__.interactive_menu", return_value=["build", "run"]), \
             patch("dotcli.__main__.build_main") as mock_build_main:

            __main__.main()
            mock_build_main.assert_called_once()

    @patch("dotcli.__main__.interactive_menu")
    def test_main_no_args_interactive_mocked(self, mock_interactive):
        """Test main with no args uses interactive menu (fully mocked)."""
        mock_interactive.return_value = ["--help"]
        with patch("sys.argv", ["dotcli"]), \
             patch("argparse.ArgumentParser.print_help") as mock_help:

            __main__.main()
            mock_help.assert_called_once()

    def test_main_invalid_command(self):
        """Test main with invalid command."""
        with patch("sys.argv", ["dotcli", "invalid"]), \
             patch("sys.stderr"):
            with pytest.raises(SystemExit):
                __main__.main()
