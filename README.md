# DotCLI

## Refactor status

This repository is a help-first, service-backed CLI with a local Web UI. See `docs/REFACTOR_PHASE_STATUS.md` for the current proven status.

To validate the current refactor gates locally:

```bash
python scripts/check_phase_gates.py phase1
python scripts/check_phase_gates.py phase2
python scripts/check_phase_gates.py phase3
python scripts/check_phase_gates.py phase4
python scripts/check_phase_gates.py phase5
python scripts/check_phase_gates.py all
```

Passing a phase gate here is supportive evidence only. Before declaring a phase
done, run the broader test suite in a normal development environment.

A command-line tool for managing dotfiles with host-specific configurations, special mapping rules, and automatic sourcing.sh generation.

## Features

- **Help-first CLI**: `dotcli` is non-interactive by default and prints help with no args
- **Optional interactive mode**: the legacy interactive flow remains opt-in via `dotcli interactive`
- **Local Web UI**: launch the browser UI with `dotcli web`
- **Shared service layer**: CLI and Web route the same core host, config, symlink, zsh, rsync, and git services
- **Stable error handling**: typed errors and exit-code mapping back the canonical command paths
- **Rich output**: presenters keep terminal formatting separate from service logic

## Installation

### Repo installer

```bash
./install-dotcli.zsh
```

The installer:

- runs with `zsh`
- discovers `python3`/`python` from your `PATH`
- creates or reuses a repo-local `.venv`
- installs with the venv's `python -m pip`
- installs runtime dependencies plus `dotcli` into that virtual environment
- defaults to an editable install from the repo root inside the venv
- creates `~/.local/bin/dotcli` and `~/.local/bin/dotcli-web` shims to the venv
  entry points so the commands are available on your normal `PATH`

Set `DOTCLI_INSTALL_MODE=regular` if you want a non-editable install.

### Manual source install

```bash
python3 -m venv .venv
.venv/bin/python -m pip install rich 'ruamel.yaml>=0.18.0' 'json5>=0.9.0'
.venv/bin/python -m pip install -e .
```

## Usage

### Web UI

Launch the local browser UI with:

```bash
dotcli web --reload
```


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

The CLI is help-first by default:

```bash
dotcli
```

Use the legacy interactive flow only when you opt into it:

```bash
dotcli interactive
```

### Web UI

Launch the local browser UI with:

```bash
dotcli web --reload
```

### Command Line

```bash
# Show host information
dotcli host-info

# Generate output
dotcli generate --verbose

# Create symlinks
dotcli symlinks create --all --verbose

# Apply generated outputs
dotcli apply --verbose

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
dotcli generate --verbose
```

## Dependencies

- Python 3.9+
- `rich` for console output
- `ruamel.yaml` for round-trip YAML parsing
- `json5` for legacy migration support
- `fzf` for the explicit legacy interactive mode only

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
