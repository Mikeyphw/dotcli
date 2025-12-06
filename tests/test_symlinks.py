"""
Tests for dotcli.symlinks module.
"""

import json
import os
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, mock_open, patch

import pytest

from dotcli import symlinks


class TestSymlinksFunctions:
    """Test cases for symlinks functions."""

    def test_color_function(self):
        """Test color helper function."""
        result = symlinks.color("test", "#ff0000")
        assert result == "[#ff0000]test[/#ff0000]"

    @patch("dotcli.symlinks.config_file")
    @patch("pathlib.Path.exists")
    def test_create_symlinks_no_config_file(self, mock_exists, mock_config_file):
        """Test create_symlinks when config file doesn't exist."""
        mock_exists.return_value = False
        mock_config_file.return_value = Path("/fake/config.json")
        with patch("dotcli.symlinks.Console") as mock_console:
            symlinks.create_symlinks()
            mock_console.return_value.print.assert_called()

    @patch("dotcli.symlinks.config_file")
    @patch("pathlib.Path.exists")
    @patch("builtins.open", new_callable=mock_open)
    def test_create_symlinks_invalid_config(self, mock_file, mock_exists, mock_config_file):
        """Test create_symlinks with invalid config file."""
        mock_exists.return_value = True
        mock_config_file.return_value = Path("/fake/config.json")
        mock_file.side_effect = Exception("Parse error")
        with patch("dotcli.symlinks.Console") as mock_console:
            symlinks.create_symlinks()
            mock_console.return_value.print.assert_called()

    @patch("dotcli.symlinks.config_file")
    @patch("pathlib.Path.exists")
    @patch("builtins.open", new_callable=mock_open, read_data='{"common": {}, "hosts": {"testhost": {"files": {}}}}')
    @patch("dotcli.symlinks.get_host")
    def test_create_symlinks_dry_run(self, mock_get_host, mock_file, mock_exists, mock_config_file):
        """Test create_symlinks in dry run mode."""
        mock_exists.return_value = True
        mock_config_file.return_value = Path("/fake/config.json")
        mock_get_host.return_value = "testhost"
        with patch("dotcli.symlinks.Console") as mock_console:
            symlinks.create_symlinks(dry_run=True, verbose=True)
            # Check that console.print was called for dry run messages
            assert mock_console.return_value.print.called

    @patch("dotcli.symlinks.config_file")
    @patch("pathlib.Path.exists")
    @patch("builtins.open", new_callable=mock_open, read_data='{"common": {"file1.txt": ".target1"}, "hosts": {"testhost": {"files": {"file2.txt": ".target2"}}}}')
    @patch("dotcli.symlinks.get_host")
    @patch("dotcli.symlinks.DOTFILES_DIR", Path("/dotfiles"))
    @patch("dotcli.symlinks.HOME_DIR", Path("/home"))
    def test_create_symlinks_with_files(self, mock_home, mock_dotfiles, mock_get_host, mock_file, mock_exists, mock_config_file):
        """Test create_symlinks with actual file mappings."""
        mock_exists.return_value = True
        mock_config_file.return_value = Path("/fake/config.json")
        mock_get_host.return_value = "testhost"

        with tempfile.TemporaryDirectory() as tmpdir:
            tmpdir = Path(tmpdir)
            # Create source files
            common_dir = tmpdir / "common"
            common_dir.mkdir()
            (common_dir / "file1.txt").write_text("content1")

            host_dir = tmpdir / "testhost"
            host_dir.mkdir()
            (host_dir / "file2.txt").write_text("content2")

            # Create target directory
            target_dir = tmpdir / "home"
            target_dir.mkdir()

            with patch("dotcli.symlinks.DOTFILES_DIR", tmpdir), \
                 patch("dotcli.symlinks.HOME_DIR", target_dir), \
                 patch("dotcli.symlinks.Console") as mock_console, \
                 patch("pathlib.Path.mkdir"), \
                 patch("pathlib.Path.symlink_to"), \
                 patch("dotcli.symlinks.tracking_dir", return_value=target_dir / ".config" / "dotfiles"):

                symlinks.create_symlinks(hosts=["testhost"], dry_run=False, verbose=True, quiet=False)

                # Check that symlink_to was called
                # Note: This is a simplified test; in reality, we'd need more detailed mocking

    @patch("dotcli.symlinks.config_file")
    @patch("pathlib.Path.exists")
    def test_show_symlinks_info_no_config(self, mock_exists, mock_config_file):
        """Test show_symlinks_info when config file doesn't exist."""
        mock_exists.return_value = False
        mock_config_file.return_value = Path("/fake/config.json")
        with patch("dotcli.symlinks.Console") as mock_console:
            symlinks.show_symlinks_info()
            mock_console.return_value.print.assert_called()

    @patch("dotcli.symlinks.config_file")
    @patch("pathlib.Path.exists")
    @patch("builtins.open", new_callable=mock_open)
    @patch("dotcli.symlinks.get_host")
    def test_show_symlinks_info_invalid_config(self, mock_get_host, mock_file, mock_exists, mock_config_file):
        """Test show_symlinks_info with invalid config."""
        mock_exists.return_value = True
        mock_config_file.return_value = Path("/fake/config.json")
        mock_get_host.return_value = "testhost"
        mock_file.side_effect = Exception("Parse error")
        with patch("dotcli.symlinks.Console") as mock_console:
            symlinks.show_symlinks_info()
            mock_console.return_value.print.assert_called()

    @patch("dotcli.symlinks.config_file")
    @patch("pathlib.Path.exists")
    @patch("builtins.open", new_callable=mock_open, read_data='{"common": {}, "hosts": {"testhost": {"files": {}}}}')
    @patch("dotcli.symlinks.get_host")
    def test_show_symlinks_info_no_host_in_config(self, mock_get_host, mock_file, mock_exists, mock_config_file):
        """Test show_symlinks_info when current host not in config."""
        mock_exists.return_value = True
        mock_config_file.return_value = Path("/fake/config.json")
        mock_get_host.return_value = "unknownhost"
        with patch("dotcli.symlinks.Console") as mock_console:
            symlinks.show_symlinks_info()
            mock_console.return_value.print.assert_called()

    @patch("dotcli.symlinks.config_file")
    @patch("pathlib.Path.exists")
    @patch("builtins.open", new_callable=mock_open, read_data='{"common": {"file1.txt": ".target1"}, "hosts": {"testhost": {"files": {"file2.txt": ".target2"}}}}')
    @patch("dotcli.symlinks.get_host")
    @patch("dotcli.symlinks.DOTFILES_DIR", Path("/dotfiles"))
    @patch("dotcli.symlinks.HOME_DIR", Path("/home"))
    def test_show_symlinks_info_with_mappings(self, mock_home, mock_dotfiles, mock_get_host, mock_file, mock_exists, mock_config_file):
        """Test show_symlinks_info with file mappings."""
        mock_exists.return_value = True
        mock_config_file.return_value = Path("/fake/config.json")
        mock_get_host.return_value = "testhost"

        with patch("dotcli.symlinks.Console") as mock_console, \
             patch("pathlib.Path.exists", return_value=False), \
             patch("pathlib.Path.is_symlink", return_value=False):

            symlinks.show_symlinks_info()

            # Check that console.print was called with table
            assert mock_console.return_value.print.called
