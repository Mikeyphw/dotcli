"""
Tests for dotcli.symlinks module.
"""

from pathlib import Path
from unittest.mock import patch

from dotcli import symlinks


class TestSymlinksFunctions:
    """Test cases for symlinks functions."""

    def test_color_function(self):
        result = symlinks.color("test", "#ff0000")
        assert result == "[#ff0000]test[/#ff0000]"

    def test_show_executable_hint_for_local_bin_target(self, tmp_path):
        source = tmp_path / "tool"
        source.write_text("#!/bin/sh\n", encoding="utf-8")
        target = Path("/fake/home/.local/bin/tool")
        assert symlinks._show_executable_hint(target, {}, source) is True

    @patch("dotcli.symlinks.config_file")
    def test_create_symlinks_no_config_file(self, mock_config_file):
        mock_config_file.return_value = Path("/fake/config.yaml")
        with patch("dotcli.symlinks.legacy_config_files", return_value=[]),              patch("dotcli.symlinks.Console") as mock_console:
            symlinks.create_symlinks()
            mock_console.return_value.print.assert_called()

    @patch("dotcli.symlinks._load_symlink_config", side_effect=ValueError("Parse error"))
    @patch("dotcli.symlinks.config_file")
    def test_create_symlinks_invalid_config(self, mock_config_file, mock_load):
        mock_config_file.return_value = Path("/fake/config.yaml")
        with patch("pathlib.Path.exists", return_value=True),              patch("dotcli.symlinks.Console") as mock_console:
            symlinks.create_symlinks()
            mock_console.return_value.print.assert_called()

    @patch("dotcli.symlinks._load_symlink_config")
    def test_create_symlinks_dry_run(self, mock_load):
        mock_load.return_value = {"common": {}, "hosts": {"testhost": {"files": {}}}}
        with patch("pathlib.Path.exists", return_value=True),              patch("dotcli.symlinks.Console") as mock_console:
            symlinks.create_symlinks(dry_run=True, verbose=True, host="testhost")
            assert mock_console.return_value.print.called

    @patch("dotcli.symlinks._load_symlink_config")
    def test_create_symlinks_uses_explicit_host(self, mock_load, tmp_path):
        dotfiles = tmp_path / "dotfiles"
        home = tmp_path / "home"
        tracking = tmp_path / "tracking"
        source = dotfiles / "host2" / "file2.txt"
        source.parent.mkdir(parents=True)
        source.write_text("host2", encoding="utf-8")
        mock_load.return_value = {
            "common": {},
            "hosts": {
                "host1": {"files": {"file1.txt": ".target1"}},
                "host2": {"files": {"file2.txt": ".target2"}},
            },
        }

        with patch("dotcli.symlinks.DOTFILES_DIR", dotfiles), patch(
            "dotcli.symlinks.HOME_DIR", home
        ), patch("dotcli.symlinks.tracking_dir", return_value=tracking), patch(
            "dotcli.symlinks.dotclirc_fragments_exist", return_value=True
        ), patch("dotcli.symlinks.Console"):
            result = symlinks.create_symlinks(host="host2")

        target = home / ".target2"
        assert result.ok is True
        assert target.is_symlink()
        assert target.resolve() == source.resolve()

    @patch("dotcli.symlinks._load_symlink_config")
    def test_show_symlinks_info_with_mappings(self, mock_load):
        mock_load.return_value = {
            "common": {"file1.txt": {"target": ".target1"}},
            "hosts": {"testhost": {"files": {"file2.txt": {"target": ".target2"}}}},
        }
        with patch("pathlib.Path.exists", return_value=True),              patch("dotcli.symlinks.Console") as mock_console,              patch("dotcli.symlinks.get_host", return_value="testhost"):
            symlinks.show_symlinks_info()
            assert mock_console.return_value.print.called
