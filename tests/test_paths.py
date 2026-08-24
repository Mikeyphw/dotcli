"""
Tests for dotcli.paths module.
"""

import importlib
import os
from pathlib import Path
from unittest.mock import patch

from dotcli import paths


class TestPaths:
    @patch.dict(os.environ, {"DOTFILES": "/custom/dotfiles"})
    def test_dotfiles_dir_custom_env(self):
        importlib.reload(paths)
        assert paths.DOTFILES_DIR == Path("/custom/dotfiles")

    @patch.dict(os.environ, {}, clear=True)
    def test_dotfiles_dir_default(self):
        importlib.reload(paths)
        assert paths.DOTFILES_DIR == paths.DOTCLI_DIR / "dotfiles"

    @patch("pathlib.Path.home")
    def test_home_dir(self, mock_home):
        mock_home.return_value = Path("/fake/home")
        importlib.reload(paths)
        assert paths.HOME_DIR == Path("/fake/home")

    @patch.dict(os.environ, {"DOTCLI_CONFIG_FILE": "custom.yaml"})
    def test_config_file_name_custom(self):
        importlib.reload(paths)
        assert paths.CONFIG_FILE_NAME == "custom.yaml"

    @patch.dict(os.environ, {}, clear=True)
    def test_config_file_name_default(self):
        importlib.reload(paths)
        assert paths.CONFIG_FILE_NAME == "dotclirc.yaml"

    @patch("dotcli.paths.DOTFILES_DIR", Path("/fake/dotfiles"))
    @patch("dotcli.paths.CONFIG_FILE_NAME", "test.yaml")
    def test_config_file(self):
        assert paths.config_file() == Path("/fake/dotfiles/bin/test.yaml")

    @patch.dict(os.environ, {}, clear=True)
    @patch("dotcli.paths.DOTFILES_DIR", Path("/fake/repo/dotfiles"))
    @patch("dotcli.paths.HOME_DIR", Path("/fake/home"))
    def test_state_file(self):
        state = paths.state_file()
        assert state.parent == Path("/fake/home/.local/state/dotcli/builder")
        assert state.name.startswith("dotfiles-")
        assert state.suffix == ".json"
        assert paths.legacy_state_file() == Path("/fake/home/.state.json")

    @patch("dotcli.paths.DOTFILES_DIR", Path("/fake/dotfiles"))
    def test_common_dir(self):
        assert paths.common_dir() == Path("/fake/dotfiles/common")

    @patch("dotcli.paths.DOTFILES_DIR", Path("/fake/dotfiles"))
    def test_host_dir(self):
        assert paths.host_dir("myhost") == Path("/fake/dotfiles/myhost")

    @patch("dotcli.paths.DOTFILES_DIR", Path("/fake/dotfiles"))
    def test_hosts_file(self):
        assert paths.hosts_file() == Path("/fake/dotfiles/bin/hosts.yaml")

    @patch("dotcli.paths.DOTFILES_DIR", Path("/fake/dotfiles"))
    def test_legacy_paths(self):
        assert paths.legacy_config_files() == [
            Path("/fake/dotfiles/bin/dotclirc.json"),
            Path("/fake/dotfiles/bin/dotclirc.json5"),
        ]
        assert paths.legacy_hosts_files() == [
            Path("/fake/dotfiles/bin/hosts.json"),
            Path("/fake/dotfiles/bin/hosts.json5"),
        ]
        assert paths.dotignore_file() == Path("/fake/dotfiles/.dotignore.yaml")
        assert paths.legacy_dotignore_files() == [
            Path("/fake/dotfiles/.dotignore.json"),
            Path("/fake/dotfiles/.dotignore.json5"),
        ]
