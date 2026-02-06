# DotCLI

A command-line tool for managing dotfiles with host-specific configurations, special mapping rules, and automatic sourcing.sh generation.

## Features

- **Host-specific configurations**: Manage different dotfile setups for different machines
- **Interactive menu**: Use fzf for an interactive command-line interface with Dracula theme
- **Symlink management**: Create and manage symlinks from your dotfiles to their target locations
- **Build system**: Automatically generate configuration files and sourcing scripts
- **Rich output**: Beautiful console output with colors and tables
- **Ignore mechanism**: Use `.dotignore` file to exclude files/folders from mapping
- **Symlink content handling**: Special handling for folders with `.symlink_content` marker

## Installation

### From PyPI (recommended)

```bash
pip install dotcli
```

### From source

```bash
git clone https://github.com/yourusername/dotcli.git
cd dotcli
pip install .
```

## Usage

After installation, you can use the `dotcli` command:

```bash
dotcli --help
```

### Interactive Mode

Run `dotcli` without arguments to enter interactive mode using fzf:

```bash
dotcli
```

### Command Line

```bash
# Show host information
dotcli host-info

# Build dotfiles
dotcli build run --verbose

# Create symlinks
dotcli symlinks create --all --verbose

# Show build information
dotcli build info

# Show symlink status
dotcli symlinks info
```

## Configuration

DotCLI looks for configuration in `$DOTFILES/bin/dotclirc.json` by default. You can override this with the `DOTCLI_CONFIG_FILE` environment variable:

```bash
export DOTCLI_CONFIG_FILE=myconfig.json
dotcli build run
```

## Dependencies

- Python 3.6+
- `rich` for console output
- `json5` for configuration parsing
- `fzf` for interactive mode (optional, falls back to help)

## Development

```bash
# Install development dependencies
pip install -e ".[dev]"

# Run tests
pytest

# Format code
black dotcli/
isort dotcli/
```

## License

MIT License
