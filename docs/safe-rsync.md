# Safe rsync engine (M29)

`dotcli rsync sync --for-host HOST --dry-run` performs a read-only, itemized native
rsync preview. Remove `--dry-run` to request a live transfer. `--all-hosts` and
the Web Operations page use the same transport and payload policy. Preview is
not authorization, a frozen source snapshot, or evidence of later success.
Preview never wakes a host or creates its destination; it may require an SSH
connection. The explicit `rsync exec` command remains a distinct, owner-authorized
remote shell operation and is not subject to this file-transfer policy.

## Transfer boundaries

The source is the selected runtime's real absolute dotfiles directory, not an
ancestor of the local home or state root. The receiver destination is always
`.dotfiles` under the configured absolute home (or configured chroot home), or
under the receiving shell's HOME when no home is configured. Root, relative,
traversing, glob-bearing, and control-character-bearing explicit home paths are
refused. Protected rsync arguments preserve spaces and quotes; the default HOME
route enters the checked home before passing the relative destination, because
protected arguments do not perform shell tilde expansion.

The receiver's fixed POSIX shell guard checks every home path component and the
`.dotfiles` root before starting rsync. Existing symlink or non-directory roots,
missing home directories, and unsafe multiply-linked destination entries are
refused. The guard requires a receiver `sh`, rsync with protected-argument
support, and `find` supporting `-links` and `-quit` when a destination exists;
failed inspection refuses transfer. The configured remote home must be a real
physical directory; select its actual path if the existing configuration uses
a symlink. Root destination creation is left to native rsync. The guard does not
create directories, rewrite configuration, or invoke owner-supplied shell code.

Native rsync does not dereference source links, keeps safe relative links, skips
unsafe links and special files, and does not descend across source filesystem
boundaries. The receiver does not use `--keep-dirlinks`; a same-name directory
can replace a destination symlink without following it. Source owner/group
identities, device files and special files are not propagated, and setuid,
setgid and sticky mode bits are stripped. Ordinary permissions and timestamps
remain managed by native rsync. Native transfer uses temporary files and rename,
not `--inplace` or retained `--partial` files.

## Exclusions and deletion policy

Fixed exclusions apply to `.git`, `.ssh`, `.gnupg` at every depth, the managed
local state and generated-shell trees at their known relative paths, and legacy
plaintext secret manifests under `bin/`. The established encrypted
`bin/env.secrets.yaml.openssl` route is preserved, with a bounded, owned,
single-link input and recognized envelope-header check before dispatch; this
is not decryption or authentication of an encrypted payload. Arbitrary private
files and unlabeled secrets outside the named exclusions remain the owner's
responsibility. `.dotignore.yaml` continues to govern mapping/sourcing, not
rsync filters. Excluded destinations are left untouched.

There is no deletion, force-removal, source-removal, or in-place mode. An
unrelated receiver file missing from the source remains intact; a nonempty
receiver directory cannot be recursively removed to replace it with a file.
Same-name ordinary file and link updates (including safe type replacement) are
still allowed. A completed update is not a backup or distributed transaction.
The sender and receiver use the same options for itemized dry-run and live sync.

## Failure and acceptance

M28's strict SSH identity, supervised deadlines, pre-dispatch wake, and no
automatic mutation replay remain in force. A partial/failed transfer or local
cancellation after dispatch may leave completed changes on the receiver; no
rollback or exactly-once remote completion is inferred. Inspect the receiver
and preview again before explicitly deciding to issue another live command.
Native rsync success means the eligible payload transferred, not that excluded
or unsafe entries were copied. The receiver guard is a bounded preflight, not
a distributed filesystem lock: noncooperating concurrent writers, malicious
remote programs/configuration, nested receiver mount aliases and external
filesystem races are outside its guarantee. Use owner-controlled receiver
paths and independently trusted current rsync/SSH installations.

The M29 tests run actual rsync sender and receiver processes through an isolated
local remote-shell fixture, including refusal paths and unchanged dry-run
observations. They do not establish real SSH host authentication, owner device
interoperability, or hosted CI24 acceptance. See [Multi-host synchronization](multi-host-sync.md) for M30 coordination and recovery.
