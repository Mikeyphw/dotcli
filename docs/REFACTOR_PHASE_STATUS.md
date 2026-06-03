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

### Phase 4 — mikomn TUI
**Status:** phase gate closed in this environment, awaiting broader non-sandbox confirmation

Implemented:
- additive `tui` entrypoint
- `mikomn`-aware runtime bootstrap
- dependency-first `mikomn[tui]` detection with explicit developer source fallback
- initial pages for dashboard, hosts, config fragments, symlinks, binaries, completions, shell assets, zsh, operations, and diagnostics
- controller/service-backed state
- mutation/action paths for symlink plan/apply, rsync/git operations, shell-asset enable/disable, and zsh mode/plugin/source normalization

Gate evidence now includes:
- `tests/test_tui_scaffold.py`
- declarative page registration + command config coverage aligned with the uploaded `mikomn` source layout
- `tests/test_tui_services.py`
- `tests/test_tui_controller.py`
- static audit confirming `dotcli/tui/*.py` does not couple back to the CLI entrypoint, questionary prompts, or fzf flows

Still needed before calling this fully closed everywhere:
- full real `mikomn` boot/navigation proof in a real environment
- live widget interaction coverage with installed `textual` + `mikomn`

### Phase 5 — parity / cleanup / docs
**Status:** phase gate closed in this environment, awaiting broader non-sandbox confirmation

Implemented:
- CLI/TUI parity tests for equivalent config, diagnostics, shell asset, zsh, rsync, and git intents
- legacy interactive helpers moved into `dotcli.cli.interaction`
- entrypoint remains a thin wrapper over `dotcli.cli.entrypoint` + `dotcli.cli.bindings`
- guide-facing docs updated for help-first CLI and additive TUI

Gate evidence now includes:
- `tests/test_cli_tui_parity.py`
- `tests/test_legacy_cleanup.py`

Still needed before calling this fully closed everywhere:
- a broader full-suite run in a real environment
- final review of legacy aliases/shims that can be deleted instead of retained for compatibility
- note: the phase-gate script is green, but the full suite has not yet completed
  to a final exit status inside this session

## Rules Going Forward

1. Do not mark a phase complete unless its documented gate is proven.
2. Do not start a new phase because “most of it is there”.
3. Prefer “implemented but not yet proven” over overstating completion.
4. When in doubt, update this file before changing architecture again.

## Recommended Next Step

Keep expanding Phase 5 parity coverage before removing more legacy entrypoint paths.
Once parity tests are green for the remaining canonical intents, continue shrinking
`dotcli/__main__.py` and update user-facing docs to match the help-first CLI and
additive TUI entrypoint.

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
