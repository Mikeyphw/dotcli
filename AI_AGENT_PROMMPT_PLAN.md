# DotCLI AI Agent Hand-Guided Plan

Use this file as a guided execution script for implementing the `dotcli` refactor and TUI work. Follow the steps in order. Do not skip ahead. Do not start a later phase until the current phase’s tests are green.

## 0. Read First

Before changing code, read these sources and treat them as authoritative:

1. [Universal CLI/TUI contract](/home/mike/Documents/docs/universal/contracts/UNIVERSAL.md)
2. [CLI contract](/home/mike/Documents/docs/CLI/contracts/CLI.md)
3. [Textual TUI contract](/home/mike/Documents/docs/TUI/contracts/TEXTUAL_TUI.md)
4. [mikomn CLI appkit](/home/mike/Documents/python_scripts/modules/mikomn/docs/cli-appkit.md)
5. [mikomn TUI shell](/home/mike/Documents/python_scripts/modules/mikomn/docs/tui-shell.md)
6. Current `dotcli` entrypoint: [/home/mike/.local/share/dotcli/dotcli/__main__.py](/home/mike/.local/share/dotcli/dotcli/__main__.py)

If any code conflicts with these docs, the docs win.

## 1. Target Outcome

Your job is to make `dotcli`:

- scriptable by default
- non-interactive by default
- contract-compliant for CLI behavior
- backed by typed errors and stable exit codes
- supported by a full Textual TUI built on `mikomn`
- organized so CLI and TUI both call the same services

The current fzf-driven “interactive by default” behavior must not remain the default user experience.

## 2. Work Style Rules

Follow these rules throughout:

- Keep business logic out of the CLI layer.
- Keep business logic out of TUI widgets.
- Keep output formatting out of services.
- Keep side effects in service/adaptor boundaries.
- Keep the same intent producing the same result across CLI and TUI.
- Use tests as gates between every phase.

If you are unsure whether something belongs in a service or a UI layer, put it in the service layer only if it can be tested without a terminal, prompt, or screen.

## 3. Phase 1: Lock Current Behavior

### What to do first
Write tests that describe what the code does today before you change any architecture.

### Capture these behaviors

- host detection and host metadata resolution
- config loading and legacy migration
- dotclirc fragment merging and splitting
- symlink generation and dry-run mode
- zsh rendering and diagnostics
- binaries and completions management
- shell assets management
- rsync and git commands
- current interactive/fzf flow
- default CLI help behavior

### Add contract tests for the future behavior

Make sure the suite includes tests that assert:

- `dotcli` with no args shows help instead of opening an interactive flow
- interactive behavior is opt-in only
- stdout is used for user output
- stderr is used for errors and warnings
- exit codes are stable
- hidden prompts are not part of the normal CLI path

### What success looks like

- The old behavior is pinned in tests.
- The intended contract behavior is pinned in tests.
- Nothing has been refactored yet.

### Gate to leave this phase

- Existing tests pass.
- New regression/contract tests pass.
- You can point to tests that clearly separate “current behavior” from “required new behavior.”

## 4. Phase 2: Extract Core Behavior

### What to do
Move real work out of presentation-heavy modules and into reusable service code.

### Start with these domains

Work through these one by one:

1. host detection and host config handling
2. dotclirc fragment IO
3. symlink planning and creation
4. zsh rendering, startup, and plugin/group logic
5. binaries and completions logic
6. shell asset management
7. rsync orchestration
8. git orchestration

### What to build

For each domain, create a service boundary that:

- accepts explicit inputs
- returns explicit results
- raises typed errors
- does not print
- does not prompt
- does not import UI frameworks
- does not branch on CLI vs TUI

### Error model to introduce

Use typed errors with stable meaning:

- `ValidationError`
- `NotFoundError`
- `PermissionError`
- `ExternalServiceError`

If you need a base error, add one and make the typed errors inherit from it.

### How to judge correctness

- invalid input raises `ValidationError`
- missing files/resources raise `NotFoundError`
- permission problems raise `PermissionError`
- subprocess/network/system problems raise `ExternalServiceError`

### Good refactor shape

Prefer one of these outcomes for each existing module:

- a thin wrapper around a new service module
- a presenter-only module
- a compatibility shim that delegates to core services

### Gate to leave this phase

- Unit tests cover the new service layer.
- Service tests do not require a TTY or Textual.
- Service outputs are deterministic for the same inputs.
- No service code prints or prompts.

## 5. Phase 3: Rebuild the CLI Boundary

### What to do
Turn the CLI into a thin parser/dispatcher/presenter layer.

### Keep the CLI responsible for only this

- parsing command line arguments
- validating shapes and obvious usage errors
- mapping typed errors to exit codes
- calling services
- rendering results

### Remove from the CLI layer

Do not keep these in the CLI boundary:

- business rules
- persistence logic
- prompt orchestration
- interface-specific branching
- ad hoc formatting inside services

### Default behavior you must enforce

- no-args `dotcli` prints help
- no interactive mode unless explicitly requested
- compatibility aliases may exist, but they must not define the new architecture

### Suggested command structure

Preserve the major domains, but make the CLI feel explicit and stable:

- host management
- config management
- generate/apply
- symlinks
- aliases/env/functions
- completions
- tools
- zsh
- binaries
- rsync
- git
- prune

Legacy names can stay as temporary shims if removing them would break users too abruptly, but the canonical path should be clear.

### Where to put presentation

Use a presenter layer for:

- Rich tables
- panels
- colored status output
- machine-readable JSON/data output
- help text formatting

### Gate to leave this phase

- CLI integration tests prove canonical commands work.
- Legacy aliases still work where intentionally preserved.
- Help output still works.
- JSON/machine output is pure and stable.
- Typed errors map to the documented exit codes.

## 6. Phase 4: Add the TUI on mikomn

### What to do
Build a real Textual TUI using `mikomn` as the required base, not as an optional helper.

### Use `mikomn` for

- app scaffolding
- theme integration
- shell/screen layout
- routing and modal handling
- page registration
- message-driven navigation
- help/command palette style overlays

### TUI design rule

The TUI must collect intent and render state. It must not own business logic.

### What to build first

Start with these screens in this order:

1. dashboard/home
2. hosts
3. config fragments
4. symlinks
5. binaries/completions
6. shell assets
7. zsh/plugin management
8. rsync/git actions
9. diagnostics and validation

### What each screen should do

Each screen should:

- show a clear list or dashboard view
- allow filtering or searching
- allow selection
- show details in a secondary pane or modal
- confirm destructive actions
- dispatch actions to services

### What to avoid

Do not put these in widgets/screens:

- persistence
- validation logic that belongs to the core
- subprocess orchestration
- output formatting that belongs in presenters

### Good interaction patterns

Include the following where appropriate:

- multi-select checklists
- detail panes
- preview panes
- confirmation dialogs
- status footer or notification area
- modal help

### Gate to leave this phase

- the TUI starts successfully through `mikomn`
- screen navigation works
- actions flow through message/handler logic
- the app can perform at least one real mutation per major domain
- TUI tests cover boot, navigation, and a mutation path

## 7. Phase 5: Parity, Cleanup, and Docs

### What to do
Once the new boundary and TUI exist, make sure the CLI and TUI truly share behavior.

### Verify parity

For equivalent intent, verify that:

- CLI and TUI call the same services
- both produce the same underlying mutations
- both render the same results in their own format
- both respect the same validation and error rules

### Cleanup order

Do cleanup only after parity tests are green:

1. remove or quarantine direct rendering from old modules
2. trim duplicate logic from entrypoints
3. reduce the old fzf-centric flow to a legacy or explicit compatibility path
4. delete dead code that is no longer used by CLI or TUI

### Documentation updates required

Update the docs so users can see:

- the canonical CLI surface
- the opt-in interactive path
- the TUI entrypoint
- the role of `mikomn`
- deprecated legacy commands if any remain

### Final gate

- full `pytest` passes
- TUI smoke tests pass
- parity tests pass
- no cleanup lands before the tests are green

## 8. Suggested Implementation Order

If you need a concrete order inside the codebase, use this:

1. add tests
2. add typed errors
3. extract pure services
4. add presenters
5. thin the CLI
6. add the `mikomn` TUI scaffold
7. wire screens to services
8. prove parity
9. remove legacy direct rendering
10. update docs

## 9. Acceptance Criteria

The work is done when all of these are true:

- `dotcli` is help-first and scriptable by default
- interactive behavior is explicit and optional
- the CLI is thin and deterministic
- the TUI is built on `mikomn`
- services are shared between CLI and TUI
- typed errors and exit codes are stable
- tests prove the contract
- docs match the implementation

## 10. Assumptions

- “Complaint” means “compliant” with the contracts.
- `mikomn` is required for the TUI.
- The TUI is additive and not the default interface.
- Legacy behavior may remain temporarily if it is needed for compatibility.
