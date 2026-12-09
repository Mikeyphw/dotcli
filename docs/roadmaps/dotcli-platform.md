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
- M09 (B): Persistent operation history
- M10 (B): Execution contract
- M11 (C): Plaintext secret containment
- M12 (C): Secret storage v2
- M13 (C): Web authentication
- M14 (C): Web security hardening
- M15 (C): Security qualification
- M16 (D): Explicit runtime context
- M17 (D): Namespaced state storage
- M18 (D): Configuration schemas
- M19 (D): Configuration concurrency
- M20 (D): Effective configuration inspector
- M21 (E): Desired-state engine
- M22 (E): Unified plan and diff
- M23 (E): Transactional builder
- M24 (E): Deployment reconciliation
- M25 (E): Deployment verification
- M26 (F): Git correctness
- M27 (F): Git recovery
- M28 (F): SSH transport
- M29 (F): Safe rsync engine
- M30 (F): Multi-host synchronization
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

Host lifecycle and dotclirc still have independent directory snapshots. Active-worker cancellation has cooperative checkpoints and owned noninteractive process-group termination. Local child exit does not establish remote or detached descendant termination; recovery-required operations retain the Web admission guard until explicit operator reconciliation. Shared cross-interface live admission is implemented in M07. M08 supplies bounded subprocess supervision for local owned processes; cross-process durable history remains M09. Rendered shell files still contain secrets with private permissions; runtime injection and legacy-output migration are outstanding. Resource locking and durable journals have local source implementation; non-cooperating writers and unrecorded legacy mutations remain outside their guaranteed recovery boundary. M02 handles metadata and atomic publication for declared leaves, not a general adversarial compare-and-swap primitive or platform-specific acceptance.
