# Multi-host synchronization (M30)

The CLI and authenticated Web Operations page share one ordered batch executor
for `rsync sync`, `rsync exec`, and Git propagation. No distributed transaction,
remote rollback, exactly-once completion, or universal cross-host convergence
is inferred from successful local command exits.

## Plan and routes

`dotcli rsync sync --all-hosts --dry-run` previews each enabled remote host in
canonical host-name order. An explicit named selection keeps selection order;
repeated logical names are deduplicated. All-host selections exclude the
current logical host; Git retains its existing all-host chroot exclusion.
`dotcli git push --all-hosts` publishes locally before remote pulls, and
`dotcli git pull --all-hosts` requests remote pushes before the local pull.
The existing single-host and local-only commands remain available.

Before the first mutation, the entire selected inventory is read and each
route is checked for enabled membership, valid SSH target/port, applicable
wake settings, and safe explicit receiver paths. For Git propagation, remote
commands are constructed from the same bound route before the local operation.
Duplicate or overlapping configured endpoints are refused rather than silently
assigning one receiver's result to another logical host. For rsync, the same
configured transport may be used with distinct, non-overlapping explicit homes;
an unknown home on a repeated transport is ambiguous. Explicit different SSH
accounts for command execution are separate configured login endpoints; an
implicit account may resolve to an explicit one and is treated as ambiguous.
Different SSH aliases, DNS answers, omitted SSH configuration defaults, account
home aliases and remote mount aliases are not verified physical identities.
The owner must not configure multiple aliases for the same logical destination.

Each unit rechecks the selected inventory; if it changed, no later unit starts.
The dispatch itself uses the privately bound route, not newly resolved
metadata. This is a cooperative configuration check, not a lock on SSH config,
DNS, the remote filesystem or all local payload bytes. Noncooperating source
changes between transfers are outside the guarantee. The native M28/M29
connection and receiver checks still run for each actual transport.

## Partial failures and recovery

Independent known failures are recorded and later independent units can run.
A failed prerequisite local Git push prevents propagation. Uncertain dispatch
(e.g. timeout, connection loss or partial rsync failure) stops all remaining
units, including a later local Git integration. No failed command is replayed.
The result lists completed, failed and not-attempted targets; durable work-unit
receipts retain actual started/succeeded/failed/interrupted counts without
publishing private arguments or target identities. A cancellation between
units retains completed work. A cancellation after dispatch is not evidence of
remote cancellation. Ordinary failure does not imply rollback of successful
changes on any host.

An observed terminal uncertain batch retains the existing shared execution
reservation even when the worker returns normally. CLI and Web refuse another
live mutation until the exact stopped reservation is reconciled. Inspect
`dotcli execution status`, affected remote hosts and their local Git/filesystem
state; once actually reconciled, explicitly acknowledge the exact reservation
with `dotcli execution reconcile ID --yes` or the Web recovery acknowledgement.
Acknowledgement releases admission, not proof of remote rollback. Preview a
fresh selection before choosing any new live operation; the engine does not
automatically retry the original batch or infer that skipped hosts need replay.

Source tests include real native rsync sender/receiver processes through an
isolated remote-shell fixture, overlapping routes, route changes, ordering,
partial failures, cancellation, and actual CLI/Web reservation lifecycle.
Live OpenSSH, owner-host/device and hosted CI24 acceptance remain separate.
