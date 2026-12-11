# Transactional builder (M23)

`dotcli generate` and the generation stage of `dotcli apply` share the native
filesystem transaction journal. The live operation retains the configuration
revision scope and collects the existing native mutations, including legacy
migration, split configuration fragments, selected host sourcing files,
generated shell context/asset files, recognized obsolete shell output and
builder-state publication. The native apply route continues to use its existing
symlink reconciliation authority. `--all-hosts` retains its sourcing-file
semantics; `--refresh` and `--delete-generated` remain explicit generation
controls. Dry-run performs no publication and creates no transaction journal.

Before generation writes, the builder rechecks the configured input scan and
observed revisions. Its private publication preimages reuse the bounded,
no-follow observations from M22; native reservation and snapshots then bind
exact destinations. Publication and commit reject competing changes instead of
silently adopting or overwriting them. Generated shell output must be absent or
carry the recognized DotCLI generation header; the existing reserved
compatibility sourcing path and configuration migration rules are preserved.
Aliased or unsupported generation leaves are refused. The public plan digest
is not authority to mutate, and private preimages are not exposed by the CLI or
Web preview. Native recovery stores sensitive bytes under its existing private
journal policy.

If a late generation step fails, the enclosing transaction restores previous
files and cache and removes its own empty scaffolding. Interrupted builds use
the existing transaction inspection/recovery workflow, not a second journal.
External conflicts are preserved and may require explicit recovery. The
transaction provides rollback, not a simultaneous multi-file visibility switch
for arbitrary external readers. Existing shell-asset private-directory mode
tightening remains in effect for security. M24 adds the unified deployment
reconciliation path; M25 completes deployment verification.

The mapping schema accepts the existing `generated` and `explicit` provenance
values emitted by the builder. Explicit mappings without a marker remain
explicit when merged with convention discovery. Dry-run host metadata reads
never migrate legacy files. Apply can normalize executable modes without
invalidating an otherwise unchanged content-based generation cache.
