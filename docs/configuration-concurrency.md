# Configuration concurrency (M19)

Live CLI commands and Web workers bind a per-operation configuration revision scope. YAML, JSON and legacy JSON5 reads remember the exact byte digest, file identity and metadata, or absence. Encrypted secret reads use the same revision mechanism **after** the secret store's own owner, mode, link and size checks. Digests are in-memory only; no revision metadata is written to user manifests or operation history.

The native transaction journal remains the only mutation reservation and rollback authority. The writer checks the observed revision after acquiring the reservation and again before activation. A conflict reports `Configuration changed since read: …; reload and retry`. Reload and repeat the intended operation; do not force it by deleting a journal or reservation. On a conflict after transaction capture, competing bytes are preserved, and any unresolved journal must be reconciled through the existing transaction recovery commands. Native publication and rollback advance only their own known revisions. Split Dotclirc writes additionally bind the set of host fragments and reserve the fragment directory for whole-manifest publication; they never recursively roll it back.

Raw `host edit`, `tool edit`, alias-manifest and function-manifest editors now edit a private temporary copy instead of a live file. The candidate must parse and pass its schema before publication. A concurrent change refuses the edit, preserving the competing live file. Unchanged edits are no-ops. Raw environment-manifest editing remains disabled; edit individual entries instead.

Library callers that perform a read/modify/write outside a coordinated CLI or Web operation must explicitly bind a scope:

```python
from dotcli.config_revisions import configuration_revision_scope
from dotcli.config_io import load_yaml, dump_yaml

with configuration_revision_scope():
    data = load_yaml(path)
    data['name'] = 'new value'
    dump_yaml(path, data)
```

For an externally retained revision, `read_revision(path)` returns `(revision, raw_bytes_or_none)` from the same stable read. `dump_yaml(..., expected_revision=revision)` and `dump_json(..., expected_revision=revision)` check that exact path-bound revision within the native reservation. Callers must validate their candidate with the relevant domain validator. No new CLI flag weakens conflict refusal. Explicit blind writes outside a revision scope retain their legacy behavior.

The scope does not give an adversarial external writer a lock or a filesystem-wide compare-and-swap guarantee. Non-cooperating programs can still race a native comparison and atomic rename. The existing transaction pre/postimage and recovery policies apply. Read-only configuration inspection remains non-mutating; effective merged configuration inspection belongs to M20.
