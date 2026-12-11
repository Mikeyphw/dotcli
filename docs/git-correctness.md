# Git correctness (M26)

DotCLI uses native Git and the existing CLI/Web execution coordinator. It does
not implement Git's object store, merge engine, or remote transport. The
`git push`, `git pull`, `git status`, and `git resolve` commands share the same
service implementations in both interfaces.

## Push and pull

Before live push/pull, verify the configured managed directory is the exact
Git worktree root, resolve the real per-worktree Git directory (also for linked
worktrees), require a named branch with a committed HEAD, and refuse an active
merge, rebase, cherry-pick, revert, sequencer/bisect, unresolved index, or
repository-routing environment overrides. Refusal happens before optional staging.

Push preserves the staged-only default; `--auto-add` explicitly opts into staging
all changes. Resolve a single named remote via branch `pushRemote`,
`remote.pushDefault`, branch upstream, or the normal sole-remote/origin fallback.
Support `push.default=simple`, `current`, `upstream` and its `tracking` alias.
`simple` requires a configured upstream, and matching branch names when pushing
to that upstream remote. Refuse `matching`, `nothing`, custom push refspecs,
mirror remotes, conflicting upstream selections, and multiple push URLs before
staging or committing. For repositories without upstream, explicitly configuring
`push.default=current` permits the single current-branch route. Unborn branches,
custom publication workflows and initial upstream configuration require explicit
native Git setup outside this command.

After optional staging, recheck branch/worktree and HEAD; before publication,
recheck them again and ensure any created commit has exactly the previously
observed HEAD as its parent. Re-resolve the destination (including its URL, which
is not printed by the preflight) and refuse changes. Push one exact object ID to
one branch with no force, mirror, implicit tag publication, or recursive submodule
publication. Native Git checks referenced submodule availability. A refused push
does not roll back a successfully created local commit or explicitly staged
files. Remote refusal is not evidence of remote rollback.

Pull selects exactly one configured named upstream branch. It is fast-forward
only, with no implicit rebase, merge commit, squash, autostash, pruning, tag fetch,
or submodule update. Reject fetch refspec destinations outside that remote's
remote-tracking namespace. A divergent or unsafe working tree is refused by
native Git; do not automatically resolve divergence. Fetch may still update
remote-tracking refs and FETCH_HEAD even if integration fails. Git status is
local-only. Push/pull dry-runs describe the operation without contacting remotes
or inspecting live routes; they do not certify that preflight would pass.

## Explicit conflict resolution

`dotcli git resolve --dry-run` previews native Git's NUL-delimited porcelain and
unmerged index stages. The live command explicitly accepts **index stage 3**
(`theirs`), not a heuristic interpretation of remote/local changes. In a rebase,
this is normally the commit being replayed, not the new upstream base. The
absence of stage 3 means deletion, including `AU`, `UD`, and `DD` statuses.

Use literal pathspecs, not wildcard expansion or shell quoting. Handle names
containing spaces, newlines, carriage returns, `->`, glob characters and
non-UTF-8 bytes. Match the status inventory with Git index entries, recheck
preimages, and verify exact stage-zero mode/object (or absence) before native
state-specific continuation. Submodule conflicts and unrecognized Git operations
are refused. If continuation leaves an unresolved operation, do not report
success; do not automatically skip, abort, reset, or continue an already-resolved
but unreviewed operation. Partial resolution is retained for native inspection;
[Git recovery (M27)](git-recovery.md) provides reviewed continuation of supported resolved operations.

The coordinator is cooperative: external Git processes, custom Git hooks,
filters, transport helpers and concurrent config editors are not locked by it.
These checks refuse observed drift and verify selected Git index entries, but do
not promise adversarial atomicity against other Git clients or remote acceptance.
No force push, implicit history rewrite, multi-host convergence proof, or
physical-device acceptance is part of M26.
