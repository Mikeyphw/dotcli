# Deployment reconciliation (M24)

Inspect the selected enabled local host before approving its reconciliation:

```zsh
dotcli plan --host phone --context user
dotcli diff --host phone --context user
dotcli reconcile --host phone --context user --yes
```

`--yes` is required for live reconciliation. `--force` additionally allows the existing native move-aside policy for unmanaged link targets, but never overrides a conflicting other-host ownership record, unsafe destination, hard-linked source requiring a chmod, or unmanaged generated output. A matching existing link is adopted into the tracking manifest; stale links are removed only if their recorded ownership still matches, with shared links released rather than deleted. Missing stale destinations are forgotten. Existing matching links with an explicit executable policy also receive the reviewed safe executable-mode repair. Identical links, tracking JSON and generated files are not republished.

The authenticated Web route `POST /api/deployment/reconcile` accepts form fields `host`, `context`, `force`, `confirm_apply` and `csrf_token`. It requires the same live execution admission as CLI, explicit confirmation, and the existing Web authentication, origin and CSRF protections. Both interfaces compile a **fresh** private plan at admission; they do not accept serialized plans, absolute destination lists or public fingerprints as authorization. The result contains counts and a public plan fingerprint, not source bytes, rendered secret content or command output. An internal retained `DeploymentPlan` may be applied only inside native exclusive execution admission with explicit approval and revalidation.

Native symlink application and selected-context Zsh/shell-asset rendering use one durable restricted filesystem transaction. The executor binds the exact private configuration, tracking and filesystem witnesses to its reserved preimages, prevents nested writers from extending the reviewed scope, and checks unchanged inputs and other ownership records before committing. The completion fingerprint is observed safely after link reconciliation, rather than replaying a stale preview. Other context files are retained. Late failure or cancellation rolls back native publications and backup moves; interrupted process recovery uses the existing transaction and execution reconciliation commands. Existing private-directory permission tightening to 0700 is retained as monotonic security hardening; it does not loosen previously insecure modes during rollback.

This is configured-local reconciliation, not discovery/generation of a new manifest, independent binary installation, remote sync or an independently verified deployment seal. `dotcli apply` continues its existing builder contract; the new reconciliation route uses the same native writers. The native journal provides recoverability, not simultaneous multi-file visibility or an adversarial filesystem compare-and-swap guarantee. [M25 verifies the resulting state independently before native commit](deployment-verification.md). No command is executed merely because a shell manifest references it.
