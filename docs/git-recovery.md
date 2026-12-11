# Git recovery (M27)

`dotcli git recovery` inspects the current managed Git worktree without creating
DotCLI admission state, updating the Git index, running recovery mutations or
contacting a remote. It reports the native operation (`merge`, `rebase`,
`cherry-pick`, `revert`, `other` or `none`), HEAD, counts of staged, unstaged,
untracked, ignored and conflicted paths, refusal reasons and a review digest.
The digest binds the exact worktree and Git directory, HEAD and symbolic ref,
Git index entries and flags, status inventory, operation metadata and effective
Git configuration. Two observations must agree. Bounded metadata reads reject
symlinks, special files and oversized native recovery state. Raw metadata,
configuration values, filenames, command output and file contents are not
published by the recovery report.

## Continuing a resolved operation

1. Inspect `dotcli git recovery` and inspect the staged resolution locally with
   native Git (for example `git diff --cached`). Resolve conflicts explicitly
   before proceeding. Existing `dotcli git resolve` retains its separate
   stage-3-selection behavior; it is not used implicitly by recovery.
2. When the report is `ready`, copy its `review` SHA-256 value.
3. Run `dotcli git continue --review REVIEW_SHA256 --yes`. Both arguments
   are required. The CLI and Web routes use the shared execution coordinator
   and supervised native Git process. Only the matching operation's native
   `--continue` command runs, with noninteractive editors accepting the reviewed
   message; no automatic fetch, push, abort, skip, reset, stash, or retry.
4. The returned report includes the native exit status and a new observation.
   `completed` requires native success and no remaining operation, conflicts,
   staged/unstaged/untracked changes or recovery refusal. `stopped` is a failure
   exit (including when post-operation observation is unavailable): inspect the new report, resolve the next conflict or review the native
   failure manually. A previous digest cannot authorize the new state.

The authenticated Web Operations page links to `GET /api/git/recovery` and
provides an explicit confirmation form for `POST /api/git/continue`. The POST
requires the existing CSRF token, the digest in `review` and
`confirm_continue=yes`. Inspection and result responses are not cacheable.
The Web API uses the same recovery implementation as the CLI.

## Refusals and limits

Unresolved conflicts, an index lock, conflicting operation markers, unsupported
operations, unstaged/untracked changes, assume-unchanged or skip-worktree flags,
autostash markers and rebase todo `exec` commands refuse continuation. For
rebase, cherry-pick and revert, ignored files also refuse continuation because
subsequent native steps may replace them. Preserve such files and review the
operation manually; DotCLI never deletes them as part of recovery. Bisect, mail application, unknown sequencer states and unborn HEAD require explicit native Git inspection. Detached HEAD is supported within a recognized operation. Empty-commit decisions remain native Git decisions.

Cancellation preserves native state for inspection and uses the existing
execution reconciliation policy; recovery does not bypass an unresolved DotCLI
reservation or filesystem journal. If a previous execution is uncertain, use
`dotcli execution status` and existing explicit reconciliation after verifying
its effects. An `idle` report is not evidence that an interrupted push reached
a remote. No remote publication or physical-device acceptance is inferred.

These are cooperative, point-in-time checks, not an adversarial lock against
external Git processes, custom hooks, filters or concurrent filesystem writers.
Git's existing configuration and hooks remain native authority; inspect those
before approval. The digest does not certify ignored-file contents or remote
state. Unsupported and destructive recovery decisions remain manual native Git
operations.
