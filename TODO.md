# TODO: Transform CLI Tool into Installable Pip Module

## Overview
Transform the existing CLI tool into an installable pip module with proper package structure, setup files, and entry points.

## Completed Steps
- [x] Made config file name configurable via DOTCLI_CONFIG_FILE environment variable in paths.py
- [x] Created dotcli/ package directory
- [x] Moved modules (builder.py, paths.py, symlinks.py) to dotcli/
- [x] Renamed dotcli.py to dotcli/__main__.py
- [x] Created dotcli/__init__.py with version info
- [x] Updated config_file() function to use CONFIG_FILE_NAME variable
- [x] Created setup.py with proper metadata and dependencies
- [x] Created pyproject.toml for modern packaging
- [x] Created README.md with installation and usage instructions
- [x] Created MANIFEST.in for package data
- [x] Created LICENSE file (MIT)
- [x] Tested package installation (works with python -m dotcli)

## Remaining Tasks
- [ ] Fix entry point script generation (dotcli command not in PATH)
- [ ] Test all functionality after packaging
- [ ] Create tests directory and basic tests
- [ ] Update documentation if needed
- [ ] Publish to PyPI (optional)

## Notes
- Package installs successfully with `pip install -e .`
- Can be run with `python -m dotcli` after installation
- Entry point script may need PATH adjustment or shell restart
- All core functionality preserved in the package structure
