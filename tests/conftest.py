"""
Pytest configuration and shared fixtures for dotcli tests.
"""

import os
import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def temp_dir():
    """Create a temporary directory for testing."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


@pytest.fixture
def mock_dotfiles_dir(temp_dir):
    """Mock dotfiles directory structure."""
    dotfiles = temp_dir / "dotfiles"
    dotfiles.mkdir()

    # Create common directory
    common = dotfiles / "common"
    common.mkdir()

    # Create host directory
    host = dotfiles / "testhost"
    host.mkdir()

    return dotfiles


@pytest.fixture
def mock_home_dir(temp_dir):
    """Mock home directory."""
    home = temp_dir / "home"
    home.mkdir()
    return home


@pytest.fixture(autouse=True)
def mock_environment_variables():
    """Mock environment variables for consistent testing."""
    original_env = dict(os.environ)

    # Only set HOSTNAME for consistency, let other tests control DOTFILES and DOTCLI_CONFIG_FILE
    if "HOSTNAME" not in os.environ:
        os.environ["HOSTNAME"] = "testhost.example.com"

    yield

    # Restore original environment
    os.environ.clear()
    os.environ.update(original_env)
