# Effective configuration inspection (M20)

`dotcli config effective --host termux --context user` reports a read-only, versioned JSON projection of the selected runtime. Without selectors, it uses normal runtime resolution. The authenticated Web endpoint is `GET /api/config/effective?host=termux&context=user`; the diagnostics page links to the default projection.

The report describes manifest sources (including legacy files, fragments, absent manifests and built-in defaults), planned mapping targets and conflicts, ignore counts, selected/excluded shell assets, plugin and tool selection, binary and completion scope, and startup order with provenance. Host startup declarations override common declarations with the same logical key. Embedded legacy completion declarations are projected using native migration rules without writing files. Overlapping shell declarations are reported without predicting arbitrary shell-code effects.

Inspection never migrates manifests, decrypts the secret store, invokes configured commands, renders generated files, or acquires mutation authority. Environment values, references, aliases' commands, function bodies, metadata and arbitrary manifest payloads are omitted. Identifiers and relative paths are reported: do not put secrets in identifiers or filenames. Local availability probes use normal runtime selectors; remote availability is explicitly deferred. This is configured intent, not an execution trace, remote verification, or installed-state comparison.

An optimistic revision scope verifies all observed files and fragment membership before returning a report. A changed input refuses the report; reload and retry. This is not a filesystem-wide atomic snapshot against non-cooperating external writers. Mapping collisions return both declarations rather than silently select a winner. Invalid input returns a sanitized diagnostic, not a raw parser exception.

| Status | CLI exit | HTTP |
|---|---:|---:|
| valid | 0 | 200 |
| conflict | 2 | 409 |
| changed | 2 | 409 |
| invalid | 2 | 422 |
| not_found | 3 | 404 |
