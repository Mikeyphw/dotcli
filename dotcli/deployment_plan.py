"""Read-only deployment planning, shared by the CLI and Web.

The public diff contains structural intent and classifications, never file
contents, link payloads, or private revision digests. A retained in-process
plan must be revalidated inside native admission before any future executor
can use it. It is not itself a mutation authorization or transaction.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from . import paths, shell_assets, zsh
from .config_revisions import (
    ConfigurationConflict,
    capture_configuration_snapshot,
    configuration_revision_scope,
    verify_configuration_snapshot,
)
from .desired_state import _canonical, compile_desired_state
from .errors import DotcliError
from .execution_coordinator import inspection_scope
from .filesystem_integrity import fingerprint, identity
from .invariants import validate_host_id
from .runtime_context import RuntimeContext, current_runtime, runtime_scope
from .services.symlinks import target_is_path_directory

SCHEMA = "dotcli.deployment-plan.v1"
MAX_OBSERVATIONS = 20000
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_TOTAL_BYTES = 64 * 1024 * 1024


class StaleDeploymentPlan(ValueError):
    """The retained plan cannot be used; a new reviewed plan is necessary."""


class UnsafeObservation(ValueError):
    """An unsafe or unsupported filesystem observation."""


@dataclass(frozen=True)
class _Observed:
    kind: str
    mode: int | None
    stamp: tuple = field(repr=False)
    link: str | None = field(default=None, repr=False)
    content: bytes | None = field(default=None, repr=False)
    entries: tuple[str, ...] | None = field(default=None, repr=False)


def _leaf_kind(info):
    if stat.S_ISREG(info.st_mode):
        return "file"
    if stat.S_ISDIR(info.st_mode):
        return "directory"
    if stat.S_ISLNK(info.st_mode):
        return "symlink"
    return "special"


def _observe(path: Path, detail: str = "metadata") -> _Observed:
    """Open each ancestor without following links; never open a special leaf.

    Parent identity, missing components, the exact leaf and optional bounded
    bytes/membership are retained privately. A second complete walk detects
    concurrent replacement, including absence becoming presence.
    """
    if not path.is_absolute() or ".." in path.parts or path == path.parent:
        raise UnsafeObservation("unsafe path")
    if not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_DIRECTORY"):
        raise UnsafeObservation("no safe directory-relative observation")
    if os.open not in os.supports_dir_fd or os.stat not in os.supports_dir_fd:
        raise UnsafeObservation("no safe directory-relative observation")
    # Android permits traversal of /data ancestors without directory-read
    # permission. O_PATH preserves safe descriptor-relative traversal there.
    flags = getattr(os, "O_PATH", os.O_RDONLY) | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(path.anchor, flags)
    parents = []
    try:
        for part in path.parts[1:-1]:
            info = os.fstat(fd)
            parents.append((identity(info), info.st_mode, info.st_uid, info.st_gid))
            try:
                child = os.open(part, flags, dir_fd=fd)
            except FileNotFoundError:
                return _Observed(
                    "absent", None, (tuple(parents), "missing-parent", part)
                )
            except OSError as exc:
                raise UnsafeObservation("unsafe or inaccessible parent") from exc
            os.close(fd)
            fd = child
        info = os.fstat(fd)
        parents.append((identity(info), info.st_mode, info.st_uid, info.st_gid))
        try:
            before = os.stat(path.name, dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            return _Observed("absent", None, (tuple(parents), "missing-leaf"))
        kind = _leaf_kind(before)
        stamp = (tuple(parents), fingerprint(before))
        link = content = entries = None
        if kind == "symlink":
            link = os.readlink(path.name, dir_fd=fd)
        elif kind == "file" and detail in {"content", "prefix", "header"}:
            f = os.open(
                path.name,
                os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0),
                dir_fd=fd,
            )
            with os.fdopen(f, "rb", buffering=0) as stream:
                if fingerprint(os.fstat(stream.fileno())) != fingerprint(before):
                    raise StaleDeploymentPlan("file changed during inspection")
                limit = MAX_FILE_BYTES + 1 if detail == "content" else 4096
                content = (
                    stream.readline(128) if detail == "header" else stream.read(limit)
                )
                if detail == "content" and len(content) > MAX_FILE_BYTES:
                    raise UnsafeObservation("file exceeds observation limit")
                if fingerprint(os.fstat(stream.fileno())) != fingerprint(before):
                    raise StaleDeploymentPlan("file changed during inspection")
        elif kind == "directory" and detail == "entries":
            child = os.open(
                path.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd
            )
            try:
                if fingerprint(os.fstat(child)) != fingerprint(before):
                    raise StaleDeploymentPlan("directory changed during inspection")
                with os.scandir(child) as scan:
                    names = []
                    for entry in scan:
                        if len(names) >= MAX_OBSERVATIONS:
                            raise UnsafeObservation(
                                "directory exceeds observation limit"
                            )
                        names.append(entry.name)
                    entries = tuple(sorted(names))
                if fingerprint(os.fstat(child)) != fingerprint(before):
                    raise StaleDeploymentPlan("directory changed during inspection")
            finally:
                os.close(child)
        try:
            after = os.stat(path.name, dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError as exc:
            raise StaleDeploymentPlan("leaf disappeared during inspection") from exc
        if fingerprint(after) != fingerprint(before):
            raise StaleDeploymentPlan("leaf changed during inspection")
        return _Observed(
            kind, stat.S_IMODE(before.st_mode), stamp, link, content, entries
        )
    finally:
        os.close(fd)


class _Observations:
    def __init__(self):
        self._rows: dict[tuple[Path, str], _Observed] = {}
        self._bytes = 0

    def get(self, path: Path, detail: str = "metadata") -> _Observed:
        key = (path, detail)
        if key not in self._rows:
            if len(self._rows) >= MAX_OBSERVATIONS:
                raise UnsafeObservation("plan exceeds observation limit")
            row = _observe(path, detail)
            self._bytes += len(row.content or b"")
            if self._bytes > MAX_TOTAL_BYTES:
                raise UnsafeObservation("plan exceeds byte limit")
            self._rows[key] = row
        return self._rows[key]

    def verify(self):
        for (path, detail), old in self._rows.items():
            try:
                new = _observe(path, detail)
            except (OSError, UnsafeObservation) as exc:
                raise StaleDeploymentPlan("observation became unsafe") from exc
            if new != old:
                raise StaleDeploymentPlan("observation changed")

    def binding(self):
        # Never retain plaintext file contents in the returned plan. Hashes,
        # raw link payloads and filesystem identity are private comparison data.
        return tuple(
            (
                str(path),
                detail,
                row.kind,
                row.mode,
                row.stamp,
                row.link,
                (
                    hashlib.sha256(row.content).digest()
                    if row.content is not None
                    else None
                ),
                row.entries,
            )
            for (path, detail), row in sorted(self._rows.items())
        )


def _under(path: Path, root: Path) -> bool:
    return path != root and root in path.parents and ".." not in path.parts


def _target_allowed(path: Path, runtime: RuntimeContext) -> bool:
    # Never claim a destination that would mutate or hide source/state roots.
    return _under(path, runtime.home) and all(
        path != root and root not in path.parents and path not in root.parents
        for root in (runtime.repository, runtime.dotfiles, runtime.state)
    )


def _absolute_link(path: Path, raw: str | None) -> Path | None:
    if raw is None:
        return None
    # Lexical comparison is safe only when source and intermediate directories
    # were independently witnessed. Do not resolve arbitrary link payloads.
    target = Path(raw)
    return Path(os.path.abspath(path.parent / target))


def _matches(path: Path, leaf: _Observed, source: Path, observations) -> bool:
    if leaf.kind != "symlink" or not leaf.link:
        return False
    raw = Path(leaf.link)
    if _absolute_link(path, leaf.link) != source:
        return False
    # Resolve relative ".." lexically only after witnessing each intervening
    # directory. A symlink ancestor changes POSIX path resolution semantics.
    if ".." in raw.parts:
        cursor = Path(raw.anchor) if raw.is_absolute() else path.parent
        parts = raw.parts[1:] if raw.is_absolute() else raw.parts
        try:
            for index, component in enumerate(parts):
                cursor = cursor.parent if component == ".." else cursor / component
                if (
                    index < len(parts) - 1
                    and cursor != cursor.parent
                    and observations.get(cursor).kind != "directory"
                ):
                    return False
        except UnsafeObservation:
            return False
    return True


def _strict_json(raw: bytes):
    def unique(rows):
        result = {}
        for key, value in rows:
            if key in result:
                raise UnsafeObservation("duplicate tracking key")
            result[key] = value
        return result

    return json.loads(raw, object_pairs_hook=unique)


def _tracking(runtime, host, observations):
    base = paths.tracking_dir()
    observations.get(base / f"{host}_symlinks.json", "content")
    directory = observations.get(base, "entries")
    if directory.kind == "absent":
        return {}, {}, None
    if directory.kind != "directory":
        raise UnsafeObservation("unsafe tracking directory")
    all_records = {}
    active_file = None
    for name in directory.entries or ():
        if not name.endswith("_symlinks.json"):
            continue
        owner = validate_host_id(name[: -len("_symlinks.json")])
        if owner in all_records:
            raise UnsafeObservation("duplicate tracking owner")
        record_file = observations.get(base / name, "content")
        if record_file.kind != "file" or record_file.content is None:
            raise UnsafeObservation("unsafe tracking file")
        if owner == host:
            active_file = record_file
        document = _strict_json(record_file.content)
        if isinstance(document, dict):
            if document.get("version", 2) != 2 or document.get("host", owner) != owner:
                raise UnsafeObservation("invalid tracking identity")
            document = document.get("links")
        if not isinstance(document, list):
            raise UnsafeObservation("invalid tracking records")
        records = {}
        for row in document:
            if not isinstance(row, dict):
                raise UnsafeObservation("invalid tracking row")
            if row.get("type", "symlink") != "symlink":
                raise UnsafeObservation("invalid tracking resource type")
            target, source = row.get("target"), row.get("source", "")
            if not isinstance(target, str) or not isinstance(source, str):
                raise UnsafeObservation("invalid tracking path")
            target_path = Path(target)
            if not target_path.is_absolute() or ".." in target_path.parts:
                raise UnsafeObservation("invalid tracking destination")
            if target_path in records:
                raise UnsafeObservation("duplicate tracked destination")
            records[target_path] = source
        all_records[owner] = records
    return (
        all_records.get(host, {}),
        {k: v for k, v in all_records.items() if k != host},
        active_file,
    )


def _record_matches(target, observed, recorded, runtime, observations):
    if not recorded:
        return False
    source = Path(recorded)
    if not _under(source, runtime.dotfiles) or not _matches(
        target, observed, source, observations
    ):
        return False
    # A stale managed link can be broken; no ancestor may escape via symlink.
    return observations.get(source).kind in {"absent", "file", "directory"}


def _other_owners(target, observed, others, runtime, observations):
    return sorted(
        host
        for host, records in others.items()
        if target in records
        and _record_matches(target, observed, records[target], runtime, observations)
    )


def _source_row(source, target, declaration, observations, runtime):
    actual = observations.get(source)
    expected = "directory" if declaration["source_type"] == "dir" else "file"
    if actual.kind != expected:
        return (
            actual,
            "source_missing" if actual.kind == "absent" else "source_type_mismatch",
            [],
        )
    chmod = []
    mode_conflict = False
    if expected == "file":
        executable = declaration["executable"]
        if executable is None and os.access(source, os.X_OK):
            data = observations.get(source, "prefix").content or b""
            executable = data.startswith(b"#!") or b"\0" in data
        if executable and actual.mode & 0o111 != 0o111:
            if actual.stamp[1][5] > 1:
                mode_conflict = True
            chmod.append(source.relative_to(runtime.dotfiles).as_posix())
    if expected == "directory" and target_is_path_directory(target):
        # Native executable directory mappings require each non-document
        # regular payload to have a shebang or binary prefix. Do not follow
        # symlink directories or inspect arbitrary targets.
        stack = [source]
        while stack:
            directory = stack.pop()
            children = observations.get(directory, "entries")
            if children.kind != "directory":
                raise StaleDeploymentPlan("payload directory changed")
            for name in children.entries or ():
                child = directory / name
                info = observations.get(child)
                if info.kind == "directory":
                    stack.append(child)
                elif (
                    info.kind == "file"
                    and not name.startswith(".")
                    and child.suffix.lower() not in {".md", ".markdown", ".txt"}
                ):
                    data = observations.get(child, "prefix").content
                    if data is None or not (data.startswith(b"#!") or b"\0" in data):
                        return actual, "invalid_executable_payload", []
                    if not os.access(child, os.X_OK):
                        if info.stamp[1][5] > 1:
                            mode_conflict = True
                        chmod.append(child.relative_to(runtime.dotfiles).as_posix())
    return (
        actual,
        "hardlinked_executable_source" if mode_conflict else None,
        sorted(chmod),
    )


def _link_rows(topology, runtime, observations, force):
    host = topology["runtime"]["host"]
    previous, others, tracking_file = _tracking(runtime, host, observations)
    desired = {}
    rows = []
    for declaration in topology["links"]:
        target = runtime.home / declaration["target"]
        source = runtime.dotfiles / declaration["source"]
        desired[target] = source
        row = {
            "resource": "link",
            "target": declaration["target"],
            "source": declaration["source"],
            "action": "blocked",
            "backup": "none",
            "precondition": {"kind": "unobserved", "ownership": "unknown"},
            "source_mode_changes": [],
        }
        rows.append(row)
        if not _target_allowed(target, runtime) or not _under(source, runtime.dotfiles):
            row["reason"] = "unsafe_destination_or_source"
            continue
        try:
            leaf = observations.get(target)
            actual, reason, chmod = _source_row(
                source, target, declaration, observations, runtime
            )
            owned = _record_matches(
                target, leaf, previous.get(target), runtime, observations
            )
            shared = _other_owners(target, leaf, others, runtime, observations)
        except UnsafeObservation:
            row["reason"] = "unsafe_filesystem_path"
            continue
        row["precondition"] = {
            "kind": leaf.kind,
            "mode": leaf.mode,
            "ownership": (
                "tracked"
                if owned
                else (
                    "shared"
                    if shared
                    else "unmanaged" if leaf.kind != "absent" else "absent"
                )
            ),
            "other_owners": shared,
        }
        row["source_precondition"] = {"kind": actual.kind, "mode": actual.mode}
        if reason:
            row["reason"] = reason
        elif _matches(target, leaf, source, observations):
            row.update(
                action="keep",
                reason="already_linked" if owned else "record_existing_link",
                source_mode_changes=chmod,
            )
        elif shared:
            row["reason"] = "other_host_owns_destination"
        elif leaf.kind == "absent":
            row.update(
                action="create", reason="missing_destination", source_mode_changes=chmod
            )
        elif owned:
            row.update(
                action="replace",
                reason="tracked_link_drift",
                backup="transaction_rollback",
                source_mode_changes=chmod,
            )
        elif leaf.kind == "special":
            row["reason"] = "unsupported_destination_type"
        elif force:
            row.update(
                action="replace",
                reason="explicit_force_required",
                backup="native_move_aside",
                source_mode_changes=chmod,
            )
        else:
            row.update(reason="unmanaged_destination", backup="force_required")
    for target, source in sorted(previous.items()):
        if target in desired:
            continue
        if not _target_allowed(target, runtime):
            rows.append(
                {
                    "resource": "link",
                    "target": "[outside permitted destination]",
                    "action": "blocked",
                    "reason": "unsafe_tracking_destination",
                    "backup": "none",
                    "precondition": {"kind": "unobserved"},
                }
            )
            continue
        row = {
            "resource": "link",
            "target": target.relative_to(runtime.home).as_posix(),
            "action": "blocked",
            "backup": "none",
            "precondition": {"kind": "unobserved"},
        }
        rows.append(row)
        try:
            leaf = observations.get(target)
            owned = _record_matches(target, leaf, source, runtime, observations)
            shared = _other_owners(target, leaf, others, runtime, observations)
        except UnsafeObservation:
            row["reason"] = "unsafe_filesystem_path"
            continue
        row["precondition"] = {
            "kind": leaf.kind,
            "ownership": "tracked" if owned else "unverified",
            "other_owners": shared,
        }
        if leaf.kind == "absent":
            row.update(action="forget", reason="stale_record_missing_leaf")
        elif not owned:
            row["reason"] = "stale_ownership_mismatch"
        elif shared:
            row.update(action="release", reason="other_host_retains_link")
        else:
            row.update(
                action="remove",
                reason="stale_owned_link",
                backup="transaction_rollback",
            )
    # Tracking must be updated even when an existing link needs only adoption.
    tracking_target = paths.tracking_dir() / f"{host}_symlinks.json"
    tracking = {
        "resource": "ownership",
        "target": tracking_target.relative_to(runtime.home).as_posix(),
        "precondition": {"kind": tracking_file.kind if tracking_file else "absent"},
        "backup": "transaction_rollback",
    }
    from .services.symlinks import _tracking_payload

    expected = _tracking_payload(
        host,
        [
            {"target": str(target), "source": str(source), "type": "symlink"}
            for target, source in desired.items()
        ],
    )
    raw = (json.dumps(expected, indent=2) + "\n").encode("utf-8")
    if not _target_allowed(tracking_target, runtime) or (
        tracking_file and tracking_file.stamp[1][5] > 1
    ):
        tracking.update(action="blocked", reason="unsafe_tracking_destination")
    elif tracking_file and tracking_file.content == raw:
        tracking.update(action="keep", reason="ownership_records_match")
    else:
        tracking.update(action="write", reason="ownership_reconciliation")
    return rows + [tracking]


def _asset_rows(topology, runtime, observations):
    rows = []
    for kind in ("binaries", "completions"):
        for declaration in topology[kind]:
            row = {
                "resource": kind,
                "id": declaration["id"],
                "source": declaration["source"],
                "target": declaration["target_name"],
                "scope": declaration["scope"],
                "backup": "none",
                "action": "inspect",
            }
            source = runtime.dotfiles / declaration["source"]
            try:
                if not _under(source, runtime.dotfiles):
                    raise UnsafeObservation("unsafe asset source")
                info = observations.get(source)
                row["precondition"] = {"kind": info.kind, "mode": info.mode}
                row["reason"] = "repository_asset_not_independent_install"
                if info.kind != "file":
                    row.update(
                        action="blocked", reason="asset_source_missing_or_unsafe"
                    )
            except UnsafeObservation:
                row.update(
                    action="blocked",
                    reason="unsafe_asset_source",
                    precondition={"kind": "unobserved"},
                )
            rows.append(row)
    return rows


def _observed_compinit(runtime, observations):
    """Mirror the native compinit fingerprint with bounded, witnessed inputs.

    A root or leaf link may resolve to a known local managed root, but we
    refuse arbitrary external link traversal and never execute a completion.
    """

    def follow(path):
        observed = observations.get(path)
        if observed.kind != "symlink":
            return path, observed
        source = _absolute_link(path, observed.link)
        if source is None or not any(
            _under(source, root) for root in (runtime.dotfiles, runtime.home)
        ):
            raise UnsafeObservation("completion source outside local roots")
        if not _matches(path, observed, source, observations):
            raise UnsafeObservation("unsafe completion link")
        resolved = observations.get(source)
        if resolved.kind in {"symlink", "special"}:
            raise UnsafeObservation("unsupported completion source")
        return source, resolved

    def record(logical, observed):
        if observed.kind == "absent":
            return f"{logical}:missing"
        info = observed.stamp[1]
        return f"{logical}:{info[7]}:{info[6]}"

    inputs = [
        zsh._default_zinit_manifest_path(),
        zsh._default_tools_manifest_path(),
        runtime.dotfiles / "common/sourcing/90-tool-init.zsh",
    ]
    lines = [record(path, follow(path)[1]) for path in inputs]
    for root in (
        runtime.home / ".completions/common",
        runtime.home / ".completions/specific",
    ):
        physical, info = follow(root)
        if info.kind == "absent":
            continue
        lines.append(record(root, info))
        if info.kind != "directory":
            continue
        files = []
        stack = [(root, physical)]
        while stack:
            logical, actual = stack.pop()
            directory = observations.get(actual, "entries")
            if directory.kind != "directory":
                raise StaleDeploymentPlan("completion directory changed")
            for name in directory.entries or ():
                child, relative = actual / name, logical / name
                item = observations.get(child)
                if item.kind == "directory":
                    stack.append((relative, child))
                elif item.kind in {"file", "symlink"}:
                    _, referent = follow(child)
                    if referent.kind == "file":
                        files.append((relative, referent))
        lines.extend(record(path, observed) for path, observed in sorted(files))
    digest = hashlib.sha256()
    for line in lines:
        digest.update(line.encode("utf-8", errors="ignore"))
        digest.update(b"\0")
    return digest.hexdigest()


def _generated_rows(topology, runtime, observations):
    host, context = (topology["runtime"][k] for k in ("host", "context"))
    # Native preview produces redacted env values and never decrypts secrets.
    shell = shell_assets.render_shell_assets(host, context, write=False)
    try:
        compinit = _observed_compinit(runtime, observations)
    except UnsafeObservation:
        startup = {}
    else:
        startup = zsh._render_zsh_impl(
            host, dry_run=True, context=context, compinit_override=compinit
        )
    outputs = {}
    for scope in shell_assets.SUPPORTED_SCOPES:
        for kind, name in (
            ("alias", "aliases"),
            ("env", "exports"),
            ("function", "functions"),
        ):
            target = shell_assets._generated_asset_file(host, context, scope, kind)
            private = kind == "env" and any(
                item["scope"] == scope and item["value_kind"] != "configured"
                for item in topology["shell_assets"]["env"]
            )
            outputs[target] = (shell[f"{scope}-{name}.sh"], 0o600, private)
    directory = zsh._render_output_dir(host)
    name = zsh._context_filename(context)
    # Dispatcher content is independent of completion discovery.
    dispatcher = "\n".join(zsh._context_dispatch_lines(host, directory))
    for filename, content in (
        (name, startup.get(name)),
        ("current.zsh", dispatcher),
        ("zshrc", dispatcher),
    ):
        outputs[directory / filename] = (content, None, False)
    # Bind encrypted source identity without reading/decrypting its content.
    if any(private for _, _, private in outputs.values()):
        observations.get(paths.env_secrets_file())
    rows, rendered = [], []
    for target, (content, mode, private) in sorted(outputs.items()):
        row = {
            "resource": "generated",
            "target": target.relative_to(runtime.home).as_posix(),
            "action": "blocked",
            "backup": "none",
            "precondition": {"kind": "unobserved"},
            "content": (
                "private_render_required"
                if private
                else "runtime_render_required" if content is None else "not_exposed"
            ),
        }
        rows.append(row)
        if not _target_allowed(target, runtime):
            row["reason"] = "unsafe_generated_destination"
            continue
        try:
            observed = observations.get(
                target, "header" if private or content is None else "content"
            )
        except UnsafeObservation:
            row["reason"] = "unsafe_generated_destination"
            continue
        row["precondition"] = {"kind": observed.kind, "mode": observed.mode}
        raw = content.encode("utf-8") if content is not None else None
        rendered.append(
            (
                str(target),
                hashlib.sha256(raw).digest() if raw is not None else None,
                mode,
                private,
            )
        )
        if observed.kind not in {"file", "absent"}:
            row["reason"] = "generated_destination_type_conflict"
        elif observed.kind == "file" and observed.stamp[1][5] > 1:
            row["reason"] = "generated_destination_hardlink"
        elif private or raw is None:
            if observed.kind == "file" and not (observed.content or b"").startswith(
                b"# Generated by dotcli."
            ):
                row["reason"] = "unmanaged_generated_destination"
            elif raw is None:
                row.update(
                    action="render_required",
                    reason="completion_inputs_require_safe_runtime_render",
                    backup="transaction_rollback",
                )
            else:
                row.update(
                    action="render_required",
                    reason="private_environment_content_not_compared",
                    backup="transaction_rollback",
                )
        elif observed.kind == "absent":
            row.update(
                action="create",
                reason="missing_generated_output",
                backup="transaction_rollback",
            )
        elif observed.content == raw and (mode is None or observed.mode == mode):
            row.update(action="keep", reason="generated_output_matches")
        elif observed.content and observed.content.startswith(
            b"# Generated by dotcli."
        ):
            row.update(
                action="replace",
                reason="generated_output_drift",
                backup="transaction_rollback",
            )
        else:
            row["reason"] = "unmanaged_generated_destination"
    root = paths.generated_shell_assets_dir()
    for directory in (root, root / host, root / host / context):
        row = {
            "resource": "generated_directory",
            "target": directory.relative_to(runtime.home).as_posix(),
            "action": "blocked",
            "backup": "transaction_rollback",
            "desired_mode": 0o700,
            "precondition": {"kind": "unobserved"},
        }
        rows.append(row)
        if not _target_allowed(directory, runtime):
            row["reason"] = "unsafe_generated_directory"
            continue
        try:
            observed = observations.get(directory)
        except UnsafeObservation:
            row["reason"] = "unsafe_generated_directory"
            continue
        row["precondition"] = {"kind": observed.kind, "mode": observed.mode}
        if observed.kind == "absent":
            row.update(action="create", reason="missing_generated_directory")
        elif observed.kind != "directory" or observed.stamp[1][3] != os.geteuid():
            row["reason"] = "unsafe_generated_directory_owner_or_type"
        elif observed.mode != 0o700:
            row.update(action="chmod", reason="private_directory_mode_drift")
        else:
            row.update(action="keep", reason="private_directory_matches")
    return rows, tuple(rendered)


@dataclass(frozen=True)
class DeploymentPlan:
    """Immutable public projection plus non-serializable private witnesses."""

    _public: bytes = field(repr=False)
    _runtime: RuntimeContext = field(repr=False)
    _binding: tuple = field(repr=False)

    @property
    def status(self):
        return json.loads(self._public)["status"]

    def as_dict(self, *, diff: bool = False) -> dict[str, Any]:
        report = json.loads(self._public)
        if "operations" in report:
            report["fingerprint"] = hashlib.sha256(self._public).hexdigest()
            if diff:
                report["operations"] = [
                    row
                    for row in report["operations"]
                    if row["action"] not in {"keep", "inspect"}
                    or row.get("reason") == "record_existing_link"
                    or row.get("source_mode_changes")
                ]
            report["view"] = "diff" if diff else "plan"
        return report

    def require_current(self) -> None:
        """Reject stale plans, not just a changed public structural fingerprint.

        A future executor must still hold native admission and recheck exact
        destination preconditions at publication. This method grants no writes.
        """
        current = current_runtime() or RuntimeContext.capture()
        if self.status != "valid" or current != self._runtime:
            raise StaleDeploymentPlan("plan is blocked or runtime changed")
        data = json.loads(self._public)
        fresh = compile_deployment_plan(
            data["runtime"]["host"], data["runtime"]["context"], force=data["force"]
        )
        if (
            fresh.status != "valid"
            or fresh._binding != self._binding
            or fresh._public != self._public
        ):
            raise StaleDeploymentPlan(
                "plan inputs or destination preconditions changed"
            )


def compile_deployment_plan(host=None, context=None, *, force=False) -> DeploymentPlan:
    runtime = current_runtime() or RuntimeContext.capture()

    def failure(status, reason, **extra):
        return DeploymentPlan(
            _canonical({"schema": SCHEMA, "status": status, "detail": reason, **extra}),
            runtime,
            (),
        )

    try:
        with runtime_scope(runtime), inspection_scope(), configuration_revision_scope():
            topology = compile_desired_state(host, context).as_dict()
            if topology["status"] != "valid":
                return failure(
                    topology["status"],
                    "Desired topology must be valid before planning.",
                    **(
                        {"conflicts": topology["conflicts"]}
                        if "conflicts" in topology
                        else {}
                    ),
                )
            if (
                not topology["runtime"]["host_enabled"]
                or zsh.resolve_runtime()["host"] != topology["runtime"]["host"]
            ):
                return failure(
                    "conflict",
                    "Live observations require the selected enabled local host.",
                )
            observations = _Observations()
            rows = _link_rows(topology, runtime, observations, bool(force))
            rows.extend(_asset_rows(topology, runtime, observations))
            generated, rendered = _generated_rows(topology, runtime, observations)
            rows.extend(generated)
            # A configured link can collide with a generated or tracking output.
            destinations = {}
            for row in rows:
                if row["resource"] in {
                    "link",
                    "ownership",
                    "generated",
                    "generated_directory",
                } and not row["target"].startswith("["):
                    destinations.setdefault(PurePosixPath(row["target"]), []).append(
                        row
                    )
            for path, claims in destinations.items():
                for claim in claims:
                    conflicts = [other for other in claims if other is not claim]
                    for parent in path.parents:
                        conflicts.extend(
                            other
                            for other in destinations.get(parent, [])
                            if not (
                                other["resource"] == "generated_directory"
                                and claim["resource"]
                                in {"generated", "generated_directory"}
                            )
                        )
                    if conflicts:
                        for row in [claim, *conflicts]:
                            row.update(
                                action="blocked",
                                reason="overlapping_deployment_destination",
                            )
            for path, claims in destinations.items():
                target = runtime.home / path
                if not _target_allowed(target, runtime):
                    continue
                for row in claims:
                    if row["action"] not in {
                        "create",
                        "replace",
                        "write",
                        "render_required",
                    }:
                        continue
                    leaf = observations.get(target)
                    if leaf.kind == "absent" and leaf.stamp[1] == "missing-parent":
                        row["create_parents"] = [
                            Path(*target.parts[: index + 1])
                            .relative_to(runtime.home)
                            .as_posix()
                            for index in range(
                                len(leaf.stamp[0]), len(target.parts) - 1
                            )
                            if _under(Path(*target.parts[: index + 1]), runtime.home)
                        ]
            observations.verify()
            verify_configuration_snapshot()
            binding = (
                capture_configuration_snapshot(),
                observations.binding(),
                rendered,
            )
            rows = sorted(rows, key=_canonical)
            counts = dict(sorted(Counter(row["action"] for row in rows).items()))
            report = {
                "schema": SCHEMA,
                "status": "conflict" if counts.get("blocked") else "valid",
                "runtime": topology["runtime"],
                "desired_fingerprint": topology["fingerprint"],
                "force": bool(force),
                "operations": rows,
                "counts": counts,
                "scope": "configured_local_deployment_selected_context",
                "fingerprint_scope": "public_preview_only",
                "mutation_authorized": False,
                "private_preconditions": "retained_in_process_only",
            }
            return DeploymentPlan(_canonical(report), runtime, binding)
    except (ConfigurationConflict, StaleDeploymentPlan):
        return failure(
            "changed", "Configuration or observed deployment changed; plan again."
        )
    except (OSError, ValueError, TypeError, RuntimeError, DotcliError) as exc:
        cause = exc.__cause__
        while cause is not None:
            if isinstance(cause, ConfigurationConflict):
                return failure(
                    "changed",
                    "Configuration or observed deployment changed; plan again.",
                )
            cause = cause.__cause__
        return failure("invalid", "Deployment cannot be inspected safely.")


def inspect_deployment_plan(host=None, context=None, *, force=False, diff=False):
    return compile_deployment_plan(host, context, force=force).as_dict(diff=diff)
