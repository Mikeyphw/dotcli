# DotCLI Refactor Phase Status

This file tracks **what is actually proven**, not what has merely been started.

It exists to keep the refactor aligned with the archived execution guide in
`AI_AGENT_PROMMPT_PLAN.md` and to prevent advancing phases without evidence.

## Current Status

### Phase 1 — contract lock
**Status:** substantially implemented, partially proven

Implemented:
- help-first no-args behavior
- interactive mode opt-in
- typed errors and stable exit codes
- stdout/stderr separation tests

Evidence:
- `tests/test_main.py`
- `tests/test_cli_contract.py`

Still needed before calling this fully closed:
- broader green proof across the full suite in a non-sandbox environment
- note: in this checkout, `pytest -q` is still being terminated by the execution
  environment after the phase-gate groups complete, so the final full-suite
  proof still needs a longer-lived run outside this session

### Phase 2 — service extraction
**Status:** gate proven in this environment, awaiting broader non-sandbox confirmation

Service boundaries now exist for:
- hosts
- dotclirc fragments
- symlinks
- zsh
- binaries
- completions
- shell assets
- rsync
- git

Evidence:
- `tests/test_*_service.py`

Gate evidence now includes:
- direct service boundary tests for all extracted domains
- static audit confirming `dotcli/services/*.py` does not print, prompt, or import UI frameworks

Still needed before calling this fully closed everywhere:
- a broader full-suite run in a real environment
- confirmation that no legacy command path still bypasses the service boundary

### Phase 3 — thin CLI boundary
**Status:** phase gate closed in this environment

Implemented:
- `dotcli/cli/runtime.py`
- `dotcli/cli/presenters.py`
- `dotcli/cli/dispatch.py`
- `dotcli/cli/parser.py`
- `dotcli/cli/entrypoint.py`
- major command families moved out of `dotcli/__main__.py`

Gate evidence now includes:
- `tests/test_main.py`
- `tests/test_cli_contract.py`
- `tests/test_cli_presenters.py`
- `tests/test_cli_runtime.py`
- `tests/test_cli_parser.py`
- `tests/test_cli_entrypoint.py`

Still needed before calling this fully closed everywhere:
- a broader full-suite run in a real environment
- centrally normalizing JSON / machine-output paths

### Phase 4 — local Web UI
- browser-based `web` entrypoint
- FastAPI + Jinja2 pages backed by the shared service layer
- web state/route coverage for dashboard, hosts, symlinks, diagnostics, tools, and operations
- cleanup coverage confirming the legacy TUI package is removed

## Phase 4 update

- Added explicit hosts, symlinks, and diagnostics screen models.
- Tightened the Phase 4 gate to require those screen modules.
- Added controller tests for confirmation-driven symlink mutation and error handling.


## Phase 5 update

- Added CLI/TUI parity coverage for config fragments, diagnostics, shell assets,
  zsh state, rsync, and git operations.
- Started entrypoint cleanup by moving command routing behind
  `_dispatch_parsed_args()` instead of keeping the full dispatch tree inline in
  `_main_impl()`.
- Updated the README to document the canonical help-first CLI, opt-in
  `interactive` flow, and additive `tui` entrypoint.


- phase3 cleanup: `dotcli.__main__` is now a thin wrapper over `dotcli.cli.bindings` + `dotcli.cli.entrypoint`.
- phase4 proof: deterministic scaffold/runtime contract tests cover all declared page families and installed-vs-dev-fallback runtime detection.
- phase5 cleanup: legacy imports removed from `dotcli.cli.bindings` and replaced with first-class CLI helpers in `dotcli.cli.interaction`.
