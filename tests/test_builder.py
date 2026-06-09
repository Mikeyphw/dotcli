"""
Tests for dotcli.builder module.
"""

import tempfile
from pathlib import Path

from dotcli.builder import load_ignore_patterns, scan_directory, scan_files, should_ignore


def test_load_ignore_patterns_yaml():
    """Test loading ignore patterns from .dotignore.yaml file."""
    with tempfile.TemporaryDirectory() as tmpdir:
        dotfiles_dir = Path(tmpdir)
        ignore_file = dotfiles_dir / ".dotignore.yaml"
        host = "testhost"

        mapping_patterns, sourcing_patterns = load_ignore_patterns(dotfiles_dir, host)
        assert mapping_patterns == []
        assert sourcing_patterns == []

        ignore_file.write_text(
            """
common:
  mapping:
    - pattern1
  sourcing:
    - pattern2
hosts:
  testhost:
    mapping:
      - pattern3
    sourcing:
      - pattern4
""".strip()
        )
        mapping_patterns, sourcing_patterns = load_ignore_patterns(dotfiles_dir, host)
        assert should_ignore("pattern1", mapping_patterns)
        assert should_ignore("pattern3", mapping_patterns)
        assert should_ignore("pattern2", sourcing_patterns)
        assert should_ignore("pattern4", sourcing_patterns)


def test_load_ignore_patterns_auto_migrates_json():
    """Test migrating legacy .dotignore.json to YAML automatically."""
    with tempfile.TemporaryDirectory() as tmpdir:
        dotfiles_dir = Path(tmpdir)
        legacy_file = dotfiles_dir / ".dotignore.json"
        legacy_file.write_text(
            '{"common":{"mapping":["pattern1"],"sourcing":["pattern2"]},"hosts":{"testhost":{"mapping":["pattern3"],"sourcing":["pattern4"]}}}'
        )

        mapping_patterns, sourcing_patterns = load_ignore_patterns(dotfiles_dir, "testhost")

        assert should_ignore("pattern1", mapping_patterns)
        assert should_ignore("pattern3", mapping_patterns)
        assert should_ignore("pattern2", sourcing_patterns)
        assert should_ignore("pattern4", sourcing_patterns)
        assert (dotfiles_dir / ".dotignore.yaml").exists()
        assert not legacy_file.exists()
        backups = list(dotfiles_dir.glob(".dotignore.json.migrated*.bak"))
        assert backups


def test_should_ignore():
    """Test should_ignore function with various patterns."""
    patterns = ["*.tmp", "cache/*", "logs"]

    assert should_ignore("file.tmp", patterns)
    assert should_ignore("cache/file.txt", patterns)
    assert should_ignore("logs", patterns)

    assert not should_ignore("file.txt", patterns)
    assert not should_ignore("logs.txt", patterns)
    assert not should_ignore("subdir/cache/file.txt", patterns)


def test_scan_directory_with_symlink_content():
    """Test scan_directory with .symlink_content marker."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        test_dir = tmpdir / "testdir"
        test_dir.mkdir()

        (test_dir / ".symlink_content").touch()
        (test_dir / "file1.txt").write_text("content1")
        (test_dir / "file2.txt").write_text("content2")
        (test_dir / "subdir").mkdir()
        (test_dir / "subdir" / "file3.txt").write_text("content3")

        dest_dict = {}
        ignore_patterns = []

        scan_directory(test_dir, Path("testdir"), "common", dest_dict, ignore_patterns)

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
        (test_dir / "file1.txt").write_text("content1")

        dest_dict = {}
        scan_directory(test_dir, Path("testdir"), "common", dest_dict, [])

        assert "testdir" in dest_dict


def test_scan_files_skips_runtime_dotcli_root():
    """Test that the runtime dotcli state tree is not regenerated as a symlink target."""
    with tempfile.TemporaryDirectory() as tmpdir:
        dotfiles_dir = Path(tmpdir)
        common_dir = dotfiles_dir / "common"
        (common_dir / "config" / "dotcli").mkdir(parents=True)
        (common_dir / "config" / "dotcli" / "README.md").write_text("docs", encoding="utf-8")

        mappings = scan_files(dotfiles_dir, "testhost")

        assert "config/dotcli" not in mappings["common"]
