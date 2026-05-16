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
- discovers `python3`/`python` from your `PATH`
- installs with `python -m pip`
- installs runtime dependencies plus `dotcli` into your user site-packages
- defaults to an editable install from the repo root

Set `DOTCLI_INSTALL_MODE=regular` if you want a non-editable install.

### Manual source install

```bash
python3 -m pip install --user rich 'ruamel.yaml>=0.18.0' 'json5>=0.9.0'
python3 -m pip install --user -e .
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
dotcli zsh startup plan -H mike_550XDA
dotcli zsh startup doctor -H mike_550XDA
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
- the managed hook now sources `~/.config/dotcli/generated/zsh/current.zsh`, which dispatches to the active context file such as `user.zsh`, `termux-root.zsh`, or `chroot-debian.zsh`
- generated shell context exports `DOTCLI_*` variables for common paths, current-host paths, and all enabled hosts from `hosts.yaml`
- runtime context can be overridden explicitly with `DOTCLI_SHELL_CONTEXT`, and chroot shells can preserve the outer machine identity with `DOTCLI_PARENT_HOST`
- editing helpers use `$EDITOR`, for example `dtf_edit current aliases`, `dtf_edit common functions`, `dtf_edit host termux exports`, `ezsh`, and `ebootstrap`
- full host zshrc files are legacy references, not the primary config surface
- `zsh_plugins.yaml` uses grouped zinit manifests with top-level `mode`, `default_group`, `groups.<name>.order`, `plugins[].order`, `phase`, and `plugins[].zinit`
- host/context matching is available through `only_hosts`, `exclude_hosts`, `contexts`, and `exclude_contexts`

Useful zsh commands:

- `dotcli zsh plugins`
- `dotcli zsh groups`
- `dotcli zsh plugins why <plugin>`
- `dotcli zsh groups why <group>`
- `dotcli zsh startup plan`
- `dotcli zsh startup doctor`
- `dotcli zsh startup plan -H termux -C chroot:debian`
- `dotcli zsh completion doctor -H termux -C termux-root`
- `dotcli zsh zinit order`
- `dotcli zsh mode set groups`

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
