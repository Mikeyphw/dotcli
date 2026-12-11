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
- **Local Web UI**: launch the browser UI with `dotcli web`
- **Responsive mobile layout**: the web UI collapses into a phone-friendly layout on narrow screens
- **Shared service layer**: CLI and Web route the same core host, config, symlink, zsh, rsync, and git services
- **Stable error handling**: typed errors and exit-code mapping back the canonical command paths
- **Rich output**: presenters keep terminal formatting separate from service logic

## Live-operation coordination and recovery

DotCLI CLI and Web live mutations share one exclusive admission reservation in
`$XDG_STATE_HOME/dotcli/execution` (default `~/.local/state/dotcli/execution`).
They must use the same private state root. A stopped or crashed operation may
retain its exact reservation until the operator reconciles its effects. Do not
remove the state files or rerun a mutation to clear a reservation.

- `dotcli execution status` reports the current reservation and whether its
  owner still holds the lock.
- `dotcli transaction list` identifies unresolved filesystem transactions.
- `dotcli transaction recover ID --yes` resumes the recorded filesystem rollback.
- `dotcli execution reconcile ID --yes` acknowledges inspection of a stopped
  operation, only after filesystem recovery. The operation ID is not the
  filesystem journal ID. Reconciliation does not prove remote rollback.

Reviewed dry-run paths, Web discovery and Git status avoid implicit legacy
migration; Git status disables optional index writes. Other CLI commands are
conservatively serialized. The coordinator is cooperative, not a lock against
external Git, SSH or filesystem clients. Cross-process Web history and foreign
worker cancellation are separate work.

Application subprocesses use a shared supervisor: ordinary calls have a
300-second deadline unless their route supplies a specific timeout, and each
captured output stream is limited to 16 MiB. Oversized output is a failure, not
a truncated success. Read-only calls and batch SSH/rsync use owned Linux
process groups even from an interactive CLI. Explicit editors and pickers keep
the terminal without an implicit deadline; credential-prompt-capable mutating
commands keep terminal access with a bounded deadline. A stopped local child
does not prove remote or independently detached descendants have stopped.
Uncertain mutation timeout or supervision failure retains the execution
reservation for explicit inspection and reconciliation.

## Installation

### Repo installer

```bash
./install.sh
```

The installer:

- runs with `bash`
- discovers `python3`/`python` from your `PATH`
- creates or reuses `~/.local/share/dotcli/venv`
- uses `pip` for the package install step
- creates `~/.local/bin/dotcli` and `~/.local/bin/dotcli-web` shims that exec the
  repo-local virtual environment

On Termux, the installer uses the alternate `pydantic` wheel source for the web
dependencies.

### Manual source install

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[web]"
```

## Usage

### Web UI

Launch the local browser UI with:

```bash
dotcli web --reload
```

The Web UI binds to localhost by default. Set `DOTCLI_WEB_AUTH_TOKEN` to enable token authentication and visit `/auth/login` to sign in with a browser session. See [Web authentication](docs/web-authentication.md) for cookie behavior and token rotation, and [Web security hardening](docs/web-security.md) for the explicit Host allowlist, trusted HTTPS proxy configuration and request limits.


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

Use `dotcli config schema` to list the supported versioned contracts and `dotcli config validate` to check the active repository without migrating or rewriting files. See [configuration schemas](docs/configuration-schemas.md) for manifest kinds, validation outcomes, and the authenticated Web endpoints.

Live configuration writes reject stale revisions instead of silently overwriting competing edits. See [configuration concurrency](docs/configuration-concurrency.md) for the editor behavior and library revision API.

Use `dotcli config effective --host HOST --context CONTEXT` to inspect merged configured intent, provenance and conflicts without migration or secret decryption. See [effective configuration](docs/effective-configuration.md).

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
- `fzf` for the command-scoped pickers used by host, binary, completion, tool, zsh, and shell-asset flows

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
