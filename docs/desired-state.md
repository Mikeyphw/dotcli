# Desired-state engine (M21)

`dotcli config desired --host HOST --context CONTEXT` and authenticated
`GET /api/config/desired?host=HOST&context=CONTEXT` expose the same
`dotcli.desired-state.v1` model. Omitted selectors use the existing runtime
identity resolver. No mutation reservation, migration, generation, secret-store
read, executable-mode inspection, command detection or target-filesystem
inspection is performed.

The immutable model contains repository-relative mapping sources and
home-relative link targets, selected shell declarations, binary and completion
assets (including read-only legacy projection), tools, plugins, startup ordering,
manifest provenance and structural conflicts. An unspecified executable policy
is represented as `infer_from_source`, not a guessed file mode. Host/context
selection is shared with the native managers; conditional availability remains
unobserved. Built-in defaults and disabled host identity are represented explicitly.

The SHA-256 fingerprint is over the ASCII canonical JSON encoding of the public
model without the fingerprint field (sorted object keys, compact separators,
no NaN). Array ordering follows selected native startup order, with canonical
tie-breaking, or deterministic structural ordering. It describes public
structure, not an executable plan. Command bodies, environment values, secret
references, raw manifest hashes, detection operands and installed state are
omitted. Identifiers and managed paths must not contain secret material. A
value-only change may deliberately leave the public fingerprint unchanged.

Duplicate and nested link targets, overlapping shell declarations and competing
asset ownership are reported as structural conflicts. Common and host assets
with the same target name may intentionally coexist on PATH; the duplicate
asset-target check is scoped accordingly. Diagnostics do not change existing
mutation authority or prove the intended deployment is feasible.

| Status | CLI exit | HTTP |
| --- | ---: | ---: |
| valid | 0 | 200 |
| not_found | 3 | 404 |
| conflict | 2 | 409 |
| changed | 2 | 409 |
| invalid | 2 | 422 |

Invalid or changed snapshots carry no partial inventory or fingerprint. The
read-only revision guard includes missing manifests and fragment membership.
Python planning consumers use `compile_desired_state()` inside their own
`configuration_revision_scope()` and recheck exact input revisions before
use. M22 must separately bind the live preimage and private input revisions;
M23 owns transactional generation. Neither a valid structural fingerprint nor
an inspection response authorizes filesystem mutation.
