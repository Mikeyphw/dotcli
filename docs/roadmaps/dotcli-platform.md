# DotCLI environment platform

Preserve OV01–OV40 and existing CLI / FastAPI / Zsh architecture. No native delivery or milestone acceptance is implied by source edits.

## Stabilization

- **HF01 (M01):** Bound symlink and managed asset rollback to exact paths
- **HF02 (M06):** Keep mutation guard until active worker finishes; report cancellation accurately
- **HF03 (M11):** Redact render results and protect generated secret files
- **HF04 (M13):** Require configured token on all HTTP routes
- **HF05 (M29):** Disable implicit rsync deletion and reject option-like SSH destinations
- **HF06 (M33):** Preserve owned environments during forced replacement and refuse unsafe paths.
- **HF06-T01 (M33/M01):** Correct native installer publication for Android hard-link restrictions, keep atomic no-clobber behavior, expose captured child diagnostics, and separate mandatory rollback identity from capability-specific hard-link tests. Superseded by T02.

- **HF01-T02 (M01):** Treat Python 3.13+ `pathlib.UnsupportedOperation` as an unavailable optional hard-link capability; retain the mandatory inode and sibling rollback test and reject unexpected errors. Owner native apply and validation passed at c13f5d3ad1c8aba358328232361c64a93e9eb5e0; hosted and device acceptance remain separate.

## Milestones

- M01 (A): Precise mutation boundaries — source implemented; native acceptance pending. Exact leaf snapshots, protected roots, explicit new-directory tracking, directory backup moves, nested rollback, and precise host/config/Zsh mutation plans. Persistent crash recovery, metadata completeness and cross-process locking belong to M02–M04.
- M02 (A): Filesystem integrity — source implementation; acceptance pending. Metadata-aware leaf rollback, descriptor-bound publication, no-clobber create, backup identity checks, encrypted candidate staging, and competing-object preservation. Linux/Termux capability refusals remain explicit. Crash recovery and writer serialization belong to M03/M04.
- M03 (A): Persistent transactions — implemented locally; persistent preimages, process interruption and verified rollback. Native acceptance pending.
- M04 (A): Resource locking — implemented locally; durable overlapping-scope reservations, stale-owner recovery and cooperative mutation preconditions. Native acceptance pending.
- M05 (A): Transaction qualification — local process-interruption, interrupted recovery, storage/quota/permission, backup and staging identity failure regressions; cumulative suite. Native and device acceptance pending.
- M06 (B): Cancellation correctness — local source implementation; cooperative checkpoints, owned-child termination, SIGINT/SIGTERM, cancellation/rollback/uncertainty state transitions, guarded Web admission and explicit reconciliation. Native acceptance pending.
- M07 (B): Shared execution coordinator — implemented locally; shared CLI/Web live admission, durable owner-death reservation, explicit reconciliation after journal recovery, worker-owned release and read-only discovery. Native acceptance pending.
- M08 (B): Subprocess supervision — implemented locally; bounded captured output and deadlines, duplex pipe handling, owned batch process groups, verified leader ownership and recovery-required execution state after uncertain timeouts. Native acceptance pending.
- M09 (B): Persistent operation history — shared durable CLI/Web live-operation metadata, terminal and reconciled outcomes, bounded private retention, and read-only inspection. Native and device acceptance pending.
- M10 (B): Execution contract — shared receipts, exact-ID cancellation, exit codes, and durable ordered Git/rsync work-unit plans, shared target and preflight semantics, opt-in Web Git propagation, and per-host symlink work units; explicit local plans for generate/apply, host lifecycle, configuration, backup pruning, secret storage, binary/completion/tool and shell asset operations; exact-carrier and complete failure-path acceptance still pending.
- M11 (C): Plaintext secret containment — source implementation; private generated paths, explicit plaintext conversion and redacted presentation. Acceptance pending.
- M12 (C): Secret storage v2 — AES-GCM authenticated storage, atomic legacy migration and key rotation. Acceptance pending. See [secret storage v2](../secret-storage-v2.md).
- M13 (C): Web authentication — source implementation; token-protected routes, browser login, bounded expiring sessions, logout/revocation, session CSRF, and stream rechecks. Native acceptance pending. See [Web authentication](../web-authentication.md).
- M14 (C): Web security hardening — source implementation: exact Host and peer checks, remote HTTPS enforcement, explicitly trusted proxies, origin/CSRF boundary, local-only browser assets, credential throttling/redaction, bounded body/time and flash cache. Native acceptance pending. See [Web security](../web-security.md).
- M15 (C): Security qualification — local security matrix, metadata and structured-log leak repairs, live loopback test; final-package and external acceptance pending. See [security qualification](../security-qualification.md).
- M16 (D): Explicit runtime context — source implementation: immutable path and host snapshot at CLI/Web entry, context-bound services, owned subprocess propagation, thread isolation and transaction guards. See [runtime context](../runtime-context.md). Acceptance pending.
- M17 (D): Namespaced state storage — runtime-keyed builder cache and CLI/Web history, namespace-bound reservation/journal visibility and recovery, shared mutation safety, explicit legacy history and safe rebuild. See [namespaced state](../namespaced-state.md). Acceptance pending.
- M18 (D): Configuration schemas — versioned registry, bounded strict decoding, shared semantic validation and read-only CLI/Web checks. See [configuration schemas](../configuration-schemas.md). Acceptance pending.
- M19 (D): Configuration concurrency
- M20 (D): Effective configuration inspector
- M21 (E): Desired-state engine — immutable configured topology, structural fingerprint, ownership conflicts, revision-checked read-only CLI/Web inspection. See [desired state](../desired-state.md). Native acceptance pending.
- M22 (E): Unified plan and diff — shared read-only deployment preview, destination preconditions, backup policy and private stale-plan witnesses. See [deployment plan](../deployment-plan.md). Native acceptance pending.
- M23 (E): Transactional builder — native generation journal, exact private publication preimages and crash recovery. See [transactional builder](../transactional-builder.md). Native acceptance pending.
- M24 (E): Deployment reconciliation — source implementation; acceptance pending. Explicit native approval, private plan preimages, restricted single-journal link/ownership/render convergence, shared ownership protection and idempotence.
- M25 (E): Deployment verification — independent post-apply readback, read-only drift detection and committed native verification references. See [deployment verification](../deployment-verification.md). Native acceptance pending.
- M26 (F): Git correctness — verified worktree/branch routing, single-object publication, fast-forward-only pulls and literal index-stage conflict resolution. See [Git correctness](../git-correctness.md). Native acceptance pending.
- M27 (F): Git recovery — read-only operation diagnostics, exact reviewed continuation, local-change protection and explicit stopped-operation results. See [Git recovery](../git-recovery.md). Native acceptance pending.
- M28 (F): SSH transport — strict host-key checking, shared supervised transport, bounded pre-dispatch wake and explicit uncertain outcomes without mutation replay. See [SSH transport](../ssh-transport.md). Native acceptance pending.
- M29 (F): Safe rsync engine — checked source and receiver roots, protected arguments, non-deleting transfers, fixed exclusions, safe links, itemized read-only previews and explicit uncertainty. See [Safe rsync](../safe-rsync.md). Native acceptance pending.
- M30 (F): Multi-host synchronization — whole-selection preflight, configured endpoint overlap refusal, private route binding, ordered Git/rsync work units and durable uncertain-batch recovery. See [Multi-host synchronization](../multi-host-sync.md). Native acceptance pending.
- M31 (G): Unified dependency authority
- M32 (G): Platform dependency resolution
- M33 (G): Atomic installation and upgrades
- M34 (G): Installation ownership
- M35 (G): Reproducible distributions
- M36 (H): Host profiles
- M37 (H): Capability detection
- M38 (H): Declarative packages
- M39 (H): Host provisioning
- M40 (H): Host lifecycle
- M41 (I): Startup profiling
- M42 (I): Plugin dependency engine
- M43 (I): Startup optimization
- M44 (I): Shell recovery
- M45 (I): Shell configuration intelligence
- M46 (J): Unified asset manifest
- M47 (J): Binary compatibility
- M48 (J): Verified asset acquisition
- M49 (J): Managed script intelligence
- M50 (J): Asset lifecycle
- M51 (K): Dashboard
- M52 (K): Configuration editors
- M53 (K): Visual deployment planning
- M54 (K): Operation center
- M55 (K): Mobile and usability
- M56 (L): CLI architecture consolidation
- M57 (L): Architecture decomposition
- M58 (L): Devtool integration
- M59 (L): Cross-platform qualification
- M60 (L): Final integration seal

## Remaining foundation

Host lifecycle and dotclirc still have independent directory snapshots. Active-worker cancellation has cooperative checkpoints and owned noninteractive process-group termination. Local child exit does not establish remote or detached descendant termination; recovery-required operations retain the Web admission guard until explicit operator reconciliation. Shared cross-interface live admission is implemented in M07. M08 supplies bounded subprocess supervision for local owned processes; M09 adds cross-process live-operation metadata; existing Web preview/output history remains a separate display cache. Rendered shell files still contain secrets with private permissions; runtime injection and legacy-output migration are outstanding. Resource locking and durable journals have local source implementation; non-cooperating writers and unrecorded legacy mutations remain outside their guaranteed recovery boundary. M02 handles metadata and atomic publication for declared leaves, not a general adversarial compare-and-swap primitive or platform-specific acceptance.
