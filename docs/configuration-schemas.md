# Configuration schemas (M18)

The semantic validators shared by normal configuration readers and writers are
registered as `dotcli.config.<kind>.v1`. The registry describes supported roots,
entry fields, format and version policy; it is not an external JSON Schema
implementation. No runtime dependencies are added. Existing YAML layouts,
comments, supported acyclic anchors, and split Dotclirc fragments remain valid.
The existing `schema_version` in `script-capabilities.yaml` must be integer 1
(legacy inventories without the marker are treated as v1). Other existing
manifest shapes have an implicit v1 contract; do not insert a new metadata key
into a host or file map. Unsupported versions are refused rather than guessed.

## Read-only checks

```sh
dotcli config schema
dotcli config schema hosts --schema-version 1
dotcli config validate
dotcli config validate dotclirc
```

Kinds: `hosts`, `dotignore`, `dotclirc`, `zsh-plugins`, `tools`, `binaries`,
`completions`, `aliases`, `env`, `functions`, `warnings`, `capabilities`, and
`env-secrets`. The catalog includes the decrypted secret payload contract, but
configuration inspection never opens or decrypts that store. Use the existing
`dotcli env secrets verify` command separately.

Validation uses the explicitly bound runtime's configured paths and shared
validators, including the same legacy normalization used for a live read.
It does not archive legacy JSON/JSON5, write canonical YAML, generate files,
acquire mutation admission or modify the state directory. Mixed monolithic and
fragment Dotclirc state is invalid. The existing explicit `split-dotclirc`
reconciliation command remains available. Missing optional manifests are
reported as `not_present`, not as verified documents. The encrypted contract
is reported as `separate_verification`. A validation exit of 0 means at least
one selected document passed and none failed; exit 2 means an invalid
configuration or unsupported schema; exit 3 means no selected document was
verified. Counts and per-kind outcomes are machine-readable JSON.

The authenticated Web API exposes `GET /api/config/schemas` and
`GET /api/config/validate`, with optional `kind` and `version` query parameters.
HTTP 200, 422 and 404 correspond to valid, invalid and not-verified outcomes.
These routes share runtime context, authentication, and the read-only services.
Validation reports contain schema identity, source format, status, and a bounded
error category, not configuration values or arbitrary YAML source snippets.

## Strict input boundary

YAML, JSON and JSON5 require unambiguous mappings; duplicate keys, recursive
aliases, duplicate anchors, nonfinite numbers, unsupported data types, invalid
UTF-8 and non-regular configuration files are refused. YAML round-trip comments
remain supported; the reduced PyYAML fallback also refuses ambiguous duplicate
merged values. Input is bounded to 8 MiB, 64 levels and 250,000 expanded nodes.
The YAML alias budget is checked before construction and again on the parsed
object. Domain validators require nonempty string mapping keys. Capability
inventories validate field names, declared policy, command lists and modes, and
supported versions before use; invalid host/context filters are rejected.

This is structural and semantic document validation, not a guarantee that a
set of valid manifests is mutually consistent or safe to deploy. Concurrent
configuration writers, effective merged configuration and deployment planning
are separate milestones. Legacy implicit migration behavior for normal live
commands is unchanged; only the inspection route is non-mutating.
