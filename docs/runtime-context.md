# Explicit runtime context (M16)

DotCLI's CLI and production Web launchers capture a local runtime identity once per invocation. `DOTCLI_REPO_ROOT` selects the repository; otherwise `DOTFILES` selects its parent, otherwise the package's existing repository fallback is used. `DOTFILES` can explicitly choose the managed tree. `HOME`, `XDG_STATE_HOME`, `DOTCLI_CONFIG_FILE` and the existing host and shell-context inputs are captured, and relative configured paths are made absolute. The managed manifest filename is validated before use. No directory or file is created merely by capture.

All bound services use the captured paths, including builder and config helpers, manifests, generated shell files, tracking, transaction journals, and execution history. The current runtime follows async requests and owned streaming worker threads; child processes receive a copied environment with the captured identity. Ambient environment edits do not redirect a running command. Context switches during a live execution or filesystem transaction are rejected.

For trusted local Python integration:

```python
from dotcli.runtime_context import RuntimeContext, runtime_scope
from dotcli.paths import config_file
from dotcli.web.app import create_app

runtime = RuntimeContext.capture()
with runtime_scope(runtime):
    active_manifest = config_file()

app = create_app(runtime_context=runtime)
```

Unbound library calls and `create_app()` retain the existing legacy compatibility interface. For an explicitly bound CLI use `dotcli.__main__.main(context=runtime)`; the production `dotcli-web` and `dotcli web` launchers bind automatically. Development reload recaptures the inherited process environment; a programmatic context that differs from it must use non-reload mode.

The runtime object does not contain credential values. Explicitly bound interactive passphrases are cached only in the active scope and cleared on exit; existing environment-provided keys and Web token configuration remain supported. Context objects and paths are trusted local setup, not HTTP request inputs. Existing host/context Web selectors remain selectors, not a way to change the repository or state root.

M17 extends this binding with [namespaced state storage](namespaced-state.md). Shared installed files and mutation safety retain their existing home/XDG domains; this does not establish multi-user authentication. Physical device and hosted acceptance remain independent.
