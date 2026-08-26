# OV40 Full Regression Release Seal

OV40 is the integration and proof overlay. It owns no new primary finding.

The machine-readable `docs/audit-closure-map.json` is generated from the original consolidated audit/roadmap and proves:

- 91/91 `CF-*` findings closed;
- 30/30 `SCF-*` findings closed;
- 162/162 `BH-*` raw findings mapped to a closed consolidated finding;
- 300/300 `SBH-*` raw findings mapped to a closed consolidated finding;
- all finding-owning overlays `OV01..OV39` have regression-test ownership;
- zero unresolved IDs remain in the closure map.

`python scripts/check_release_seal.py` performs strict manifest/source and language-syntax checks. On the final Termux/Devtool validation host it requires both Bash and Zsh. Construction hosts that do not provide Zsh may use `--allow-missing-shell-tools`, but that is not the final release invocation.

The full Devtool apply for OV40 is intentionally validation-enabled. It should run the configured package build/install and complete pytest matrix, including wheel-outside-checkout smoke, Web/SSE history coverage, shell/parser/completion regressions, script failure-injection suites, and OV40 closure checks.

## Construction evidence

- full pytest matrix split across four timeout-safe batches: **636 passed, 4 skipped, 0 failed**;
- the four skips are Zsh-execution tests because the construction container has no `zsh` executable;
- enabled manifest syntax inventory: **60 Python, 56 Bash, 12 Zsh, 7 other/opaque assets**;
- Python syntax and Bash syntax passed for all enabled assets of those languages;
- strict Zsh syntax remains mandatory in the final Devtool validation and is not waived by the artifact;
- package wheel/sdist and outside-checkout import smoke passed after making `pyproject.toml` the single metadata authority;
- the only construction warning left in the full matrix is an upstream Starlette TestClient cookie deprecation.

## Termux portability hardening (v3)

The final seal validation environment installs the shipped-script test dependencies PyYAML and tqdm, SV watcher libc access uses the process C runtime rather than a glibc-only soname, and completion doctor independently diagnoses a missing local `current.zsh`.
## Shipped-script dependency metadata (v4)

The final Devtool Python source audit scans the managed dotfile utilities as well as the Dotcli package. Their host-specific/runtime dependencies are now declared in the `managed-scripts` optional dependency group rather than the base or `dev` environment. This keeps the audit truthful while avoiding automatic installation of heavy or platform-specific packages on Termux. The import/distribution aliases covered by this metadata include `PIL`/Pillow, `bs4`/beautifulsoup4, `gi`/PyGObject, `dotenv`/python-dotenv, `charset_normalizer`/charset-normalizer, and `inotify_simple`/inotify-simple.


## Independent raw-audit replay hardening (v5)

A post-v4 replay against the complete bug-hunting audit found that the closure map was structurally complete but some OV25/OV26/OV28 script manifestations were only backed by generic systemic tests. The v5 corrective seal fixes the confirmed surviving manifestations, adds `tests/test_ov40_raw_audit_closure_hotfix.py`, and requires every raw finding owned by OV25, OV26, or OV28 to cite that direct regression suite in addition to its original overlay test. The phase-7 gate and static release checker enforce this evidence policy.

The corrective pass also reconciles host-deployed Yazi configuration/keymaps, removes fixed-user/obsolete common and chroot startup paths, and aligns `sshhelper` capability metadata with its actual `ssh`/`rsync` transport implementation.


### v5 validation evidence

After the corrective replay and proof hardening, the exact repository test inventory contains 69 test modules and passes **659 tests with 4 environment-dependent Zsh/tool skips and 0 failures** in timeout-safe batches. The direct raw-audit hotfix suite itself has no audited-defect skip. `scripts/check_release_seal.py --allow-missing-shell-tools` passes on the construction host; strict final Devtool validation still requires Zsh and therefore must run without that construction-only flag on the Termux host.
