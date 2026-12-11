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


@pytest.fixture(autouse=True)
def isolated_transaction_journals(monkeypatch, tmp_path_factory):
    from dotcli import transaction_journal

    journal_path = tmp_path_factory.mktemp("transaction-state") / "journals"
    monkeypatch.setattr(transaction_journal, "journal_root", lambda: journal_path)


@pytest.fixture
def crash_environment(tmp_path, monkeypatch):
    from dotcli import transaction_journal as journal

    root = tmp_path / "state" / "dotcli" / "transactions"
    monkeypatch.setattr(journal, "journal_root", lambda: root)
    env = dict(
        os.environ,
        XDG_STATE_HOME=str(tmp_path / "state"),
        PYTHONPATH=str(Path(__file__).resolve().parents[1]),
    )
    work = tmp_path / "work"
    work.mkdir()
    return work, env, root


@pytest.fixture
def reviewed_git_route(monkeypatch):
    """Isolate command-sequencing tests from the real read-only route probe.

    M26 exercises the native probe against actual repositories separately.
    """
    from dotcli import git

    before = git.GitContext("refs/heads/main", "1" * 40, Path("/test/git"))
    after = git.GitContext(before.branch, "2" * 40, before.git_dir)
    target = git.GitTarget("origin", before.branch, b"/test/remote")
    monkeypatch.setattr(git, "_mutation_context", lambda repo: before)
    monkeypatch.setattr(
        git,
        "_assert_context",
        lambda repo, ctx, *, committed=False: after if committed else before,
    )
    monkeypatch.setattr(git, "_push_target", lambda repo, ctx: target)
    monkeypatch.setattr(git, "_pull_target", lambda repo, ctx: target)
    return before, after, target
