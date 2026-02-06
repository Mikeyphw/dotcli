"""
Tests for dotcli.builder module.
"""

import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

from dotcli.builder import load_ignore_patterns, should_ignore, scan_directory


def test_load_ignore_patterns():
    """Test loading ignore patterns from .dotignore.json file."""
    with tempfile.TemporaryDirectory() as tmpdir:
        dotfiles_dir = Path(tmpdir)
        ignore_file = dotfiles_dir / ".dotignore.json"
        host = "testhost"
        
        # Test with no file
        mapping_patterns, sourcing_patterns = load_ignore_patterns(dotfiles_dir, host)
        assert mapping_patterns == []
        assert sourcing_patterns == []
        
        # Test with file containing patterns
        ignore_data = {
            "common": {
                "mapping": ["pattern1"],
                "sourcing": ["pattern2"]
            },
            "hosts": {
                host: {
                    "mapping": ["pattern3"],
                    "sourcing": ["pattern4"]
                }
            }
        }
        ignore_file.write_text(json.dumps(ignore_data))
        mapping_patterns, sourcing_patterns = load_ignore_patterns(dotfiles_dir, host)
        assert mapping_patterns == ["pattern1", "pattern3"]
        assert sourcing_patterns == ["pattern2", "pattern4"]



def test_should_ignore():
    """Test should_ignore function with various patterns."""
    patterns = ["*.tmp", "cache/*", "logs"]

    # Should ignore
    assert should_ignore("file.tmp", patterns)
    assert should_ignore("cache/file.txt", patterns)
    assert should_ignore("logs", patterns)

    # Should not ignore
    assert not should_ignore("file.txt", patterns)
    assert not should_ignore("logs.txt", patterns)
    assert not should_ignore("subdir/cache/file.txt", patterns)


def test_scan_directory_with_symlink_content():
    """Test scan_directory with .symlink_content marker."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        test_dir = tmpdir / "testdir"
        test_dir.mkdir()
        
        # Create .symlink_content marker
        (test_dir / ".symlink_content").touch()
        
        # Create some files
        (test_dir / "file1.txt").write_text("content1")
        (test_dir / "file2.txt").write_text("content2")
        (test_dir / "subdir").mkdir()
        (test_dir / "subdir" / "file3.txt").write_text("content3")
        
        dest_dict = {}
        ignore_patterns = []
        
        scan_directory(test_dir, Path("testdir"), "common", dest_dict, ignore_patterns)
        
        # Should only map immediate files, not subdir
        assert "testdir/file1.txt" in dest_dict
        assert "testdir/file2.txt" in dest_dict
        assert "testdir/subdir/file3.txt" not in dest_dict
        assert ".symlink_content" not in [entry.get("target") for entry in dest_dict.values()]


def test_scan_directory_without_symlink_content():
    """Test scan_directory without .symlink_content marker."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        test_dir = tmpdir / "testdir"
        test_dir.mkdir()
        
        # Create some files and subdirs
        (test_dir / "file1.txt").write_text("content1")
        (test_dir / "subdir").mkdir()
        (test_dir / "subdir" / "file2.txt").write_text("content2")
        
        dest_dict = {}
        ignore_patterns = []
        
        scan_directory(test_dir, Path("testdir"), "common", dest_dict, ignore_patterns)
        
        # Should map the directory itself, not recurse
        assert "testdir" in dest_dict
        assert dest_dict["testdir"]["type"] == "dir"
        # Should not map files or subdirs individually
        assert "testdir/file1.txt" not in dest_dict
        assert "testdir/subdir" not in dest_dict


def test_generate_sourcing_sh_with_ignores():
    """Test generate_sourcing_sh applies sourcing ignores."""
    from dotcli.builder import generate_sourcing_sh
    import io
    import sys
    from contextlib import redirect_stdout
    
    with tempfile.TemporaryDirectory() as tmpdir:
        dotfiles_dir = Path(tmpdir)
        host = "testhost"
        
        # Create ignore file
        ignore_file = dotfiles_dir / ".dotignore.json"
        ignore_data = {
            "common": {
                "sourcing": ["common/sourcing/ignored.sh"]
            },
            "hosts": {
                host: {
                    "sourcing": ["testhost/sourcing/ignored2.sh"]
                }
            }
        }
        ignore_file.write_text(json.dumps(ignore_data))
        
        # Create sourcing directories and files
        (dotfiles_dir / "common" / "sourcing").mkdir(parents=True)
        (dotfiles_dir / "common" / "sourcing" / "included.sh").touch()
        (dotfiles_dir / "common" / "sourcing" / "ignored.sh").touch()
        (dotfiles_dir / host / "sourcing").mkdir(parents=True)
        (dotfiles_dir / host / "sourcing" / "included2.sh").touch()
        (dotfiles_dir / host / "sourcing" / "ignored2.sh").touch()
        
        # Capture stdout for dry_run
        captured_output = io.StringIO()
        with redirect_stdout(captured_output):
            generate_sourcing_sh(dotfiles_dir, host, {}, dry_run=True)
        
        output = captured_output.getvalue()
        
        # Check that included files are in output, ignored are not
        assert "included.sh" in output
        assert "included2.sh" in output
        assert "ignored.sh" not in output
        assert "ignored2.sh" not in output
