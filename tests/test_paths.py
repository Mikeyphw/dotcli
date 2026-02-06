"""
Tests for dotcli.paths module.
"""

import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

from dotcli import paths


class TestPaths:
    """Test cases for path-related functions."""

    @patch.dict(os.environ, {"DOTFILES": "/custom/dotfiles"})
    def test_dotfiles_dir_custom_env(self):
        """Test DOTFILES_DIR with custom environment variable."""
        # Reload the module to pick up the new environment
        import importlib
        importlib.reload(paths)
        assert paths.DOTFILES_DIR == Path("/custom/dotfiles")

    @patch.dict(os.environ, {}, clear=True)
    def test_dotfiles_dir_default(self):
        """Test DOTFILES_DIR with default value."""
        # Reload the module to pick up the new environment
        import importlib
        importlib.reload(paths)
        expected = paths.DOTCLI_DIR / "dotfiles"
        assert paths.DOTFILES_DIR == expected

    @patch("pathlib.Path.home")
    def test_home_dir(self, mock_home):
        """Test HOME_DIR."""
        mock_home.return_value = Path("/fake/home")
        # Reload the module to get the new value
        import importlib
        importlib.reload(paths)
        assert paths.HOME_DIR == Path("/fake/home")

    @patch.dict(os.environ, {"DOTCLI_CONFIG_FILE": "custom.json"})
    def test_config_file_name_custom(self):
        """Test CONFIG_FILE_NAME with custom environment variable."""
        # Reload the module to pick up the new environment
        import importlib
        importlib.reload(paths)
        assert paths.CONFIG_FILE_NAME == "custom.json"

    @patch.dict(os.environ, {}, clear=True)
    def test_config_file_name_default(self):
        """Test CONFIG_FILE_NAME with default value."""
        assert paths.CONFIG_FILE_NAME == "dotclirc.json"

    @patch("dotcli.paths.DOTFILES_DIR", Path("/fake/dotfiles"))
    @patch("dotcli.paths.CONFIG_FILE_NAME", "test.json")
    def test_config_file(self):
        """Test config_file function."""
        expected = Path("/fake/dotfiles/bin/test.json")
        assert paths.config_file() == expected

    @patch("dotcli.paths.HOME_DIR", Path("/fake/home"))
    def test_state_file(self):
        """Test state_file function."""
        expected = Path("/fake/home/.state.json")
        assert paths.state_file() == expected

    @patch("dotcli.paths.DOTFILES_DIR", Path("/fake/dotfiles"))
    def test_common_dir(self):
        """Test common_dir function."""
        expected = Path("/fake/dotfiles/common")
        assert paths.common_dir() == expected

    @patch("dotcli.paths.DOTFILES_DIR", Path("/fake/dotfiles"))
    def test_host_dir(self):
        """Test host_dir function."""
        expected = Path("/fake/dotfiles/myhost")
        assert paths.host_dir("myhost") == expected

    @patch("dotcli.paths.DOTFILES_DIR", Path("/fake/dotfiles"))
    def test_hosts_json(self):
        """Test hosts_json function."""
        expected = Path("/fake/dotfiles/bin/hosts.json")
        assert paths.hosts_json() == expected

    @patch("dotcli.paths.DOTFILES_DIR", Path("/fake/dotfiles"))
    def test_sourcing_dir(self):
        """Test sourcing_dir function."""
        expected = Path("/fake/dotfiles/myhost")
        assert paths.sourcing_dir("myhost") == expected

    @patch("dotcli.paths.DOTFILES_DIR", Path("/fake/dotfiles"))
    def test_sourcing_file(self):
        """Test sourcing_file function."""
        sourcing_dir_path = Path("/fake/dotfiles/myhost")
        expected = sourcing_dir_path / "sourcing.sh"
        assert paths.sourcing_file(sourcing_dir_path) == expected

    @patch("dotcli.paths.HOME_DIR", Path("/fake/home"))
    def test_backup_dir(self):
        """Test backup_dir function."""
        expected = Path("/fake/home/.dotfiles_backups/20231201_120000")
        assert paths.backup_dir("20231201_120000") == expected

    @patch("dotcli.paths.DOTFILES_DIR", Path("/fake/dotfiles"))
    def test_zsh_config(self):
        """Test zsh_config function."""
        expected = Path("/fake/dotfiles/common/zsh-config.sh")
        assert paths.zsh_config() == expected

    @patch("dotcli.paths.HOME_DIR", Path("/fake/home"))
    def test_tracking_dir(self):
        """Test tracking_dir function."""
        expected = Path("/fake/home/.config/dotfiles")
        assert paths.tracking_dir() == expected
