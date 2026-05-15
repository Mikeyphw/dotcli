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

### Repo installer

```bash
./install-dotcli.zsh
```

The installer:

- runs with `zsh`
- uses `/home/mike/.local/share/mise/installs/python/3.13.13/bin/python`
- uses `/home/mike/.local/share/mise/installs/python/latest/bin/pip`
- installs runtime dependencies plus `dotcli` into your user site-packages
- defaults to an editable install from the repo root

Set `DOTCLI_INSTALL_MODE=regular` if you want a non-editable install.

### Manual source install

```bash
'/home/mike/.local/share/mise/installs/python/latest/bin/pip' install --user rich 'ruamel.yaml>=0.18.0' 'json5>=0.9.0'
'/home/mike/.local/share/mise/installs/python/latest/bin/pip' install --user -e .
```

## Usage

After installation, you can use the `dotcli` command:

```bash
dotcli --help
```

For the zsh flow, render the generated shell artifacts once and install the managed hook:

```bash
dotcli zsh render -H mike_550XDA
dotcli zsh hook install
dotcli zsh completion install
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

DotCLI looks for configuration in `$DOTFILES/bin/dotclirc.yaml` by default. Legacy `dotclirc.json`, `dotclirc.json5`, `hosts.json`, `hosts.json5`, `.dotignore.json`, and `.dotignore.json5` files are migrated automatically when their YAML replacements do not yet exist.

The preferred zsh architecture is:

- local `~/.zshrc` is a thin bootstrap with the managed `dotcli zsh` hook
- repo-managed shell behavior lives in `dotclirc.yaml`, `zsh_plugins.yaml`, and sourced fragments under `dotfiles/common` and host directories
- generated shell context exports `DOTCLI_*` variables for common paths, current-host paths, and all enabled hosts from `hosts.yaml`
- editing helpers use `$EDITOR`, for example `dtf_edit current aliases`, `dtf_edit common functions`, `dtf_edit host termux exports`, `ezsh`, and `ebootstrap`
- full host zshrc files are legacy references, not the primary config surface

Sync is manual-first through `dotcli rsync ...` and `dotcli git ...`; the older `dotsync` login/exit helpers are transition-only.

```bash
export DOTCLI_CONFIG_FILE=myconfig.yaml
dotcli build run
```

## Dependencies

- Python 3.9+
- `rich` for console output
- `ruamel.yaml` for round-trip YAML parsing
- `json5` for legacy migration support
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
