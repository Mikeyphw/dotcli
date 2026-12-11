"""Apply an in-process M22 plan under native admission and one M23 journal."""

from __future__ import annotations

import hashlib
from pathlib import Path

from . import paths, zsh
from .asset_transactions import FilesystemTransaction
from .cancellation import checkpoint
from .config_revisions import (
    configuration_revision_scope,
    verify_configuration_snapshot,
)
from .deployment_plan import (
    DeploymentPlan,
    StaleDeploymentPlan,
    _Observations,
    _observe,
    _tracking,
    compile_deployment_plan,
)
from .deployment_verification import verify_reconciled_plan
from .errors import ExternalServiceError, ValidationError
from .execution_coordinator import current_execution_identifier, inspection_scope
from .execution_progress import local_operation
from .generation_preconditions import builder_render_scope
from .runtime_context import current_runtime
from .services import symlinks


def _record_sources(records):
    return {Path(key): row["source"] for key, row in records.items()}


def _apply(plan: DeploymentPlan):
    report = plan.as_dict()
    runtime = current_runtime()
    if runtime is None or runtime != plan._runtime:
        raise StaleDeploymentPlan("Runtime changed before reconciliation")
    host, context = (report["runtime"][key] for key in ("host", "context"))
    with inspection_scope(), configuration_revision_scope():
        plan.require_current()
        tracking = paths.tracking_dir()
        tracking_file = tracking / f"{host}_symlinks.json"
        ownership = _Observations()
        previous, others, _ = _tracking(runtime, host, ownership)
        ownership.verify()
        specs = symlinks.plan_symlinks(
            zsh._load_dotclirc(),
            target_hosts=[host],
            dotfiles_dir=runtime.dotfiles,
            home_dir=runtime.home,
        )
        desired = {str(spec.target): spec for spec in specs[host]}
        planned = {
            str(runtime.home / row["target"]): str(runtime.dotfiles / row["source"])
            for row in report["operations"]
            if row["resource"] == "link" and "source" in row
        }
        if planned != {target: str(spec.source) for target, spec in desired.items()}:
            raise StaleDeploymentPlan("Native mapping roster differs from plan")
        observed = _Observations()
        mutable = {
            runtime.home / row["target"]
            for row in report["operations"]
            if row["resource"] in {"link", "ownership", "generated"}
        }
        native_paths = symlinks._symlink_transaction_paths(
            specs=specs[host],
            previous={},
            stale=[str(target) for target in previous if str(target) not in desired],
            tracking_base=tracking,
            host_name=host,
        )
        mutable.update(native_paths)
        mutable.update(
            runtime.dotfiles / source
            for row in report["operations"]
            for source in row.get("source_mode_changes", [])
        )
        for path in sorted(mutable):
            observed.get(path, "content")
        observed.verify()
        owner_binding = tuple(
            row
            for row in ownership.binding()
            if Path(row[0]) not in {tracking, tracking_file}
        )

        def verify_other_owners():
            fresh = _Observations()
            _, current_others, _ = _tracking(runtime, host, fresh)
            fresh.verify()
            binding = tuple(
                row
                for row in fresh.binding()
                if Path(row[0]) not in {tracking, tracking_file}
            )
            if current_others != others or binding != owner_binding:
                raise StaleDeploymentPlan("Other ownership records changed")

        def verify_ownership(records, other_records):
            verify_other_owners()
            fresh = _Observations()
            current, _, _ = _tracking(runtime, host, fresh)
            if (
                current != previous
                or _record_sources(records) != previous
                or {name: _record_sources(rows) for name, rows in other_records.items()}
                != others
            ):
                raise StaleDeploymentPlan("Ownership preimage changed")
            original = ownership.get(tracking_file, "content")
            actual = fresh.get(tracking_file, "content")
            if (actual.kind, actual.content, actual.link) != (
                original.kind,
                original.content,
                original.link,
            ):
                raise StaleDeploymentPlan("Active ownership record changed")

        def verify_preimages(snapshots):
            plan.require_current()
            observed.verify()
            for path, snap in snapshots.items():
                old = observed.get(path, "content")
                if snap.kind != (
                    "directory-move" if old.kind == "directory" else old.kind
                ):
                    raise StaleDeploymentPlan("Native snapshot type differs from plan")
                if old.kind == "absent":
                    continue
                stamp = old.stamp[1]
                if (
                    snap.identity != tuple(stamp[:2])
                    or snap.mode != old.mode
                    or snap.links != stamp[5]
                    or snap.metadata is None
                    or snap.metadata.uid != stamp[3]
                    or snap.metadata.gid != stamp[4]
                    or snap.metadata.mtime_ns != stamp[7]
                    or (old.kind == "file" and snap.data != old.content)
                    or (old.kind == "symlink" and snap.link_target != old.link)
                ):
                    raise StaleDeploymentPlan("Native snapshot differs from plan")

        def verify_inputs():
            for path, detail, kind, mode, stamp, link, digest, entries in plan._binding[
                1
            ]:
                path = Path(path)
                if path in mutable or any(path in target.parents for target in mutable):
                    continue
                now = _observe(path, detail)
                # A sibling may remain absent beneath a newly created scaffold.
                # Existing ancestor identities must still match the preimage.
                if (
                    kind == now.kind == "absent"
                    and stamp[1] == "missing-parent"
                    and now.stamp[0][: len(stamp[0])] == stamp[0]
                    and any(
                        parent in target.parents
                        for parent in path.parents
                        for target in mutable
                        if parent != runtime.home and runtime.home in parent.parents
                    )
                ):
                    continue
                actual = (
                    now.kind,
                    now.mode,
                    now.stamp,
                    now.link,
                    (
                        hashlib.sha256(now.content).digest()
                        if now.content is not None
                        else None
                    ),
                    now.entries,
                )
                if actual != (kind, mode, stamp, link, digest, entries):
                    raise StaleDeploymentPlan("Read-only deployment input changed")

        with FilesystemTransaction(
            sorted(mutable),
            directories=[tracking],
            move_only=[spec.target for spec in specs[host]],
            collect_nested=True,
            restrict_nested=True,
            verify_preimages=verify_preimages,
        ) as transaction:
            checkpoint()
            result = symlinks.apply_symlink_plan(
                specs,
                tracking_base=tracking,
                force=report["force"],
                verify_ownership=verify_ownership,
            )
            if not result["ok"]:
                raise ExternalServiceError("Native symlink reconciliation failed")
            verify_inputs()
            with builder_render_scope():
                zsh.render_zsh(host, context=context, reconcile=True)
            verify_other_owners()
            verify_inputs()
            verify_configuration_snapshot()
            verification = verify_reconciled_plan(plan)
            verify_other_owners()
            verify_inputs()
            verify_configuration_snapshot()
            transaction.commit(deployment_verification=verification)
            transaction_id = transaction.identifier
        return {
            "schema": "dotcli.deployment-reconciliation.v1",
            "status": "reconciled",
            "host": host,
            "context": context,
            "plan_fingerprint": report["fingerprint"],
            "verification": verification,
            "transaction_id": transaction_id,
            "execution_id": current_execution_identifier(),
            "created": len(result["created"]),
            "removed_or_released": len(result["removed"]),
            "kept": len(result["skipped"]),
            "backups": len(result["backups"]),
            "scope": "configured_local_deployment_selected_context",
        }


def apply_deployment_plan(plan: DeploymentPlan, *, approved: bool = False):
    """Require explicit approval and an existing native exclusive admission."""
    if not approved or current_execution_identifier() is None:
        raise ValidationError(
            "Reconciliation requires explicit native execution admission"
        )
    if not isinstance(plan, DeploymentPlan) or plan.status != "valid":
        raise ValidationError("Deployment plan is blocked; resolve conflicts first")
    return local_operation(_apply, plan)


def reconcile_deployment(host=None, context=None, *, force=False, approved=False):
    if not approved or current_execution_identifier() is None:
        raise ValidationError(
            "Reconciliation requires explicit native execution admission"
        )
    return apply_deployment_plan(
        compile_deployment_plan(host, context, force=force), approved=True
    )
