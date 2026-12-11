from __future__ import annotations

import getpass
import os
import re
import shlex
import stat
import sys
from contextlib import suppress
from copy import deepcopy
from pathlib import Path
from typing import Any

from dotcli.runtime_context import (
    current_runtime,
    prompted_secret,
    remember_prompted_secret,
    runtime_env,
    runtime_path,
)

from .asset_transactions import (
    FilesystemTransaction,
    ensure_transaction_directory,
    mark_mutation_conflict,
    mutation_scope,
    transaction_roots,
    verify_mutation_parent,
)
from .cancellation import run_cancellable
from .config_io import atomic_write_text, dump_yaml, load_yaml
from .config_revisions import configuration_exists
from .config_validation import (
    format_config_error,
    validate_aliases_config,
    validate_env_config,
    validate_env_secrets_config,
    validate_functions_config,
)
from .filesystem_integrity import PublicationConflict, publish_file
from .host_resolution import get_host
from .invariants import validate_context_id, validate_host_id
from .paths import (
    DOTFILES_DIR,
    aliases_file,
    env_file,
    env_secrets_file,
    functions_file,
    generated_shell_assets_dir,
)

SECRET_KEY_ENV = "DOTCLI_SECRET_KEY"
SECRET_NAME_RE = re.compile(
    r"(secret|token|password|passwd|api[_-]?key|private[_-]?key|access[_-]?key|auth)",
    re.IGNORECASE,
)
SHELL_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
FUNCTION_START_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*\(\)\s*\{\s*$")
ASSET_KINDS = ("alias", "env", "function")
VALID_SCOPES = {"common", "pc-common", "host"}
PC_COMMON_SCOPE = "pc-common"
SUPPORTED_SCOPES = ("common", PC_COMMON_SCOPE, "host")
MANAGED_STUB_HEADER = "# Managed by dotcli. Do not edit managed entries here."
TERMUX_HOSTS = {"termux", "termux_root"}


def _empty_alias_manifest() -> dict[str, Any]:
    return {"aliases": {}}


def _empty_env_manifest() -> dict[str, Any]:
    return {"env": {}}


def _empty_functions_manifest() -> dict[str, Any]:
    return {"functions": {}}


def _empty_secret_manifest() -> dict[str, Any]:
    return {"secrets": {}}


def _load_manifest(path: Path, validator: Any, empty_factory: Any) -> dict[str, Any]:
    if not configuration_exists(path):
        return empty_factory()
    try:
        data = load_yaml(path)
        validator(data, path)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        raise ValueError(format_config_error(exc, path)) from exc
    return dict(data) if isinstance(data, dict) else empty_factory()


def _save_manifest(path: Path, validator: Any, data: dict[str, Any]) -> None:
    validator(data, path)
    dump_yaml(path, data)


def load_aliases_manifest(path: Path | None = None) -> dict[str, Any]:
    return _load_manifest(
        path or aliases_file(), validate_aliases_config, _empty_alias_manifest
    )


def save_aliases_manifest(data: dict[str, Any], path: Path | None = None) -> None:
    _save_manifest(path or aliases_file(), validate_aliases_config, data)


def load_env_manifest(path: Path | None = None) -> dict[str, Any]:
    return _load_manifest(path or env_file(), validate_env_config, _empty_env_manifest)


def save_env_manifest(data: dict[str, Any], path: Path | None = None) -> None:
    for entry in (data.get("env", {}) or {}).values():
        if (
            isinstance(entry, dict)
            and _secret_like(str(entry.get("name", "")))
            and not entry.get("secret_ref")
        ):
            raise ValueError(
                "Secret-like environment values must use encrypted storage."
            )
    _save_manifest(path or env_file(), validate_env_config, data)


def load_functions_manifest(path: Path | None = None) -> dict[str, Any]:
    return _load_manifest(
        path or functions_file(), validate_functions_config, _empty_functions_manifest
    )


def save_functions_manifest(data: dict[str, Any], path: Path | None = None) -> None:
    _save_manifest(path or functions_file(), validate_functions_config, data)


def _secret_passphrase_available() -> bool:
    return bool(prompted_secret() or os.environ.get(SECRET_KEY_ENV, "").strip())


def _interactive_secret_prompt_available() -> bool:
    return bool(
        getattr(sys.stdin, "isatty", lambda: False)()
        and getattr(sys.stderr, "isatty", lambda: False)()
    )


def _ensure_secret_passphrase(target: Path, *, operation: str) -> str:
    current = prompted_secret() or os.environ.get(SECRET_KEY_ENV, "").strip()
    if current:
        return current
    if not _interactive_secret_prompt_available():
        raise ValueError(f"{SECRET_KEY_ENV} is required to {operation} {target}")
    prompt = f"Enter passphrase for {target.name}: "
    entered = getpass.getpass(prompt).strip()
    if not entered:
        raise ValueError(
            f"{SECRET_KEY_ENV} prompt was empty; cannot {operation} {target}"
        )
    if current_runtime() is None:
        os.environ[SECRET_KEY_ENV] = entered  # legacy unbound caller compatibility
    else:
        remember_prompted_secret(entered)
    return entered


def _decode_secret_store(raw: bytes, passphrase: str) -> dict[str, str]:
    from . import secret_store

    if secret_store.store_format(raw) == "v2":
        return secret_store.decrypt(raw, passphrase)
    # OpenSSL legacy CBC is not authenticated. Read the already verified file
    # descriptor bytes via stdin, never reopen a potentially changed path.
    result = run_cancellable(
        [
            "openssl",
            "enc",
            "-aes-256-cbc",
            "-d",
            "-pbkdf2",
            "-pass",
            f"env:{SECRET_KEY_ENV}",
        ],
        mutating=False,
        check=False,
        capture_output=True,
        input=raw,
        env={**os.environ, SECRET_KEY_ENV: passphrase},
        capture_limit=secret_store.MAX_STORE,
    )
    if result.returncode != 0:
        raise ValueError("Failed to decrypt legacy secret store.")
    # No parser exception text may expose decrypted credentials.
    with suppress(Exception):
        data = load_yaml_from_string(result.stdout.decode("utf-8"))
        if set(data) != {"secrets"} or not isinstance(data["secrets"], dict):
            raise ValueError("Invalid legacy payload.")
        validate_env_secrets_config(data, Path("legacy-secret-store"))
        return dict(data["secrets"])
    raise ValueError("Failed to decrypt legacy secret store.")


def load_env_secrets(path: Path | None = None) -> dict[str, str]:
    from . import secret_store

    target = path or env_secrets_file()
    raw = secret_store.read_ciphertext(target)
    if raw is None:
        return {}
    key = _ensure_secret_passphrase(target, operation="decrypt")
    return _decode_secret_store(raw, key)


def _publish_secret_store(
    target: Path, values: dict[str, str], key: str, previous: bytes | None
) -> None:
    from . import secret_store

    validate_env_secrets_config({"secrets": values}, target)
    ciphertext = secret_store.encrypt(values, key)
    if secret_store.decrypt(ciphertext, key) != values:
        raise ValueError("Secret store self-verification failed.")
    witness = verify_mutation_parent(target)

    def write(fd: int) -> None:
        with os.fdopen(os.dup(fd), "wb") as stream:
            stream.write(ciphertext)
            stream.flush()
        if secret_store.read_ciphertext(target) != previous:
            raise PublicationConflict(target)

    try:
        publish_file(
            target, write, mode=0o600, witness=witness, create_only=previous is None
        )
    except PublicationConflict as exc:
        mark_mutation_conflict(exc.path)
        raise


def save_env_secrets(secrets: dict[str, str], path: Path | None = None) -> None:
    from . import secret_store

    target = path or env_secrets_file()
    # Recheck under the same existing transaction/lock boundary as publication.
    with mutation_scope([target]):
        previous = secret_store.read_ciphertext(target)
        key = _ensure_secret_passphrase(target, operation="encrypt")
        if previous is not None:
            _decode_secret_store(previous, key)
        _publish_secret_store(target, secrets, key, previous)


def secret_storage(action: str, *, new_passphrase: str | None = None) -> dict:
    """Metadata-only status, verification, migration and credential rotation."""
    from . import secret_store

    target = env_secrets_file()
    if action == "status":
        raw = secret_store.read_ciphertext(target)
        return {"format": secret_store.store_format(raw), "verified": False}
    if action == "verify":
        raw = secret_store.read_ciphertext(target)
        if raw is None:
            raise ValueError("No secret store exists.")
        fmt = secret_store.store_format(raw)
        key = _ensure_secret_passphrase(target, operation="decrypt")
        _decode_secret_store(raw, key)
        return {"format": fmt, "verified": fmt == "v2", "readable": True}
    if action == "contain":
        return contain_plaintext_secrets()
    if action not in {"migrate", "rotate"}:
        raise ValueError("Unsupported secret storage action.")
    with mutation_scope([target]):
        raw = secret_store.read_ciphertext(target)
        if raw is None:
            raise ValueError("No secret store exists.")
        fmt = secret_store.store_format(raw)
        key = _ensure_secret_passphrase(target, operation="decrypt")
        values = _decode_secret_store(raw, key)
        if action == "rotate":
            new_passphrase = (new_passphrase or "").strip()
            if not new_passphrase or new_passphrase == key:
                raise ValueError("A distinct nonempty new passphrase is required.")
            key = new_passphrase
        changed = fmt != "v2" or action == "rotate"
        if changed:
            _publish_secret_store(target, values, key, raw)
            final = secret_store.read_ciphertext(target)
            if final is None or secret_store.decrypt(final, key) != values:
                raise ValueError("Secret store publication verification failed.")
    return {
        "format": "v2",
        "verified": True,
        "changed": changed,
        "legacy_authenticity_verified": False if fmt == "legacy-cbc" else None,
    }


def contain_plaintext_secrets() -> dict:
    """Explicitly migrate all named plaintext credentials in one transaction."""
    with mutation_scope([env_file(), env_secrets_file()]):
        data = load_env_manifest()
        entries = data.get("env", {})
        pending = [
            (key, entry)
            for key, entry in entries.items()
            if _secret_like(str(entry.get("name", ""))) and not entry.get("secret_ref")
        ]
        if not pending:
            return {"changed": False, "converted": 0}
        secrets = _load_secret_store_for_mutation()
        owners = _secret_ref_owners(data)
        for key, entry in pending:
            ref = key.lower()
            if ref in secrets or ref in owners:
                raise ValueError("Cannot migrate an occupied secret reference.")
            secrets[ref] = str(entry.pop("value", ""))
            entry["secret_ref"] = ref
            # Previously inferred metadata can contain credential fragments.
            entry["tags"] = []
            entry["description"] = ""
        save_env_secrets(secrets)
        save_env_manifest(data)
    return {"changed": True, "converted": len(pending)}


def _secret_ref_owners(env_data: dict[str, Any]) -> dict[str, list[str]]:
    owners: dict[str, list[str]] = {}
    for key, entry in (env_data.get("env", {}) or {}).items():
        if not isinstance(entry, dict):
            continue
        ref = str(entry.get("secret_ref", "") or "").strip()
        if ref:
            owners.setdefault(ref, []).append(str(key))
    return owners


def _load_secret_store_for_mutation() -> dict[str, str]:
    target = env_secrets_file()
    if not target.exists():
        return {}
    return load_env_secrets(target)


def load_yaml_from_string(text: str) -> dict[str, Any]:
    from .config_io import parse_yaml

    return dict(parse_yaml(text, Path("legacy-secret-store")))


def _entry_key(name: str, scope: str, host: str | None = None) -> str:
    if scope == "host" and host:
        return f"{host}__{name}"
    if scope == PC_COMMON_SCOPE:
        return f"{PC_COMMON_SCOPE}__{name}"
    return name


def _resolve_runtime(
    host: str | None = None, context: str | None = None
) -> dict[str, str]:
    resolved_host = host or runtime_env("DOTCLI_PARENT_HOST") or get_host()
    explicit_context = context or runtime_env("DOTCLI_SHELL_CONTEXT", "").strip()
    if explicit_context:
        resolved_context = explicit_context
    elif os.geteuid() == 0 and runtime_env("TERMUX_VERSION"):
        resolved_context = "termux-root"
    elif os.geteuid() == 0 and runtime_env("SUDO_USER"):
        resolved_context = "sudo"
    elif os.geteuid() == 0:
        resolved_context = "root-login"
    else:
        resolved_context = "user"
    return {"host": resolved_host, "context": resolved_context}


def _host_matches(entry: dict[str, Any], host: str) -> bool:
    scope = str(entry.get("scope", "common"))
    if scope == PC_COMMON_SCOPE and host in TERMUX_HOSTS:
        return False
    return not (scope == "host" and str(entry.get("host", "") or "") != host)


def _context_matches(entry: dict[str, Any], context: str) -> bool:
    only_contexts = set(entry.get("contexts", []) or [])
    exclude_contexts = set(entry.get("exclude_contexts", []) or [])
    if only_contexts and context not in only_contexts:
        return False
    return context not in exclude_contexts


def _entry_matches(entry: dict[str, Any], host: str, context: str) -> bool:
    return (
        bool(entry.get("enabled", True))
        and _host_matches(entry, host)
        and _context_matches(entry, context)
    )


def _scope_sort_key(entry: dict[str, Any]) -> tuple[int, str]:
    scope = str(entry.get("scope", "common"))
    if scope == "common":
        return (0, "")
    if scope == PC_COMMON_SCOPE:
        return (1, "")
    return (2, str(entry.get("host", "") or ""))


def _entry_sort_key(
    name: str, entry: dict[str, Any]
) -> tuple[int, tuple[int, str], str]:
    return (int(entry.get("order", 50) or 50), _scope_sort_key(entry), name)


def _manifest_section(kind: str) -> str:
    return {"alias": "aliases", "env": "env", "function": "functions"}[kind]


def _load_manifest_for_kind(kind: str) -> dict[str, Any]:
    if kind == "alias":
        return load_aliases_manifest()
    if kind == "env":
        return load_env_manifest()
    return load_functions_manifest()


def manifest_path_for_kind(kind: str) -> Path:
    if kind == "alias":
        return Path(aliases_file())
    if kind == "env":
        return Path(env_file())
    return Path(functions_file())


def _save_manifest_for_kind(kind: str, data: dict[str, Any]) -> None:
    if kind == "alias":
        save_aliases_manifest(data)
    elif kind == "env":
        save_env_manifest(data)
    else:
        save_functions_manifest(data)


def _source_file_for(kind: str, scope: str, host: str | None = None) -> Path:
    if scope == "common":
        return (
            runtime_path("dotfiles", DOTFILES_DIR)
            / "common"
            / "sourcing"
            / f"{'aliases' if kind == 'alias' else 'exports' if kind == 'env' else 'functions'}.sh"
        )
    if scope == PC_COMMON_SCOPE:
        suffix = (
            "aliases"
            if kind == "alias"
            else "exports" if kind == "env" else "functions"
        )
        return (
            runtime_path("dotfiles", DOTFILES_DIR)
            / "common"
            / "sourcing"
            / f"{PC_COMMON_SCOPE}-{suffix}.sh"
        )
    if not host:
        raise ValueError("host-scoped source files require host")
    return (
        runtime_path("dotfiles", DOTFILES_DIR)
        / host
        / "home_sourcing"
        / f"{'aliases' if kind == 'alias' else 'exports' if kind == 'env' else 'functions'}.sh"
    )


def _generated_asset_file(host: str, context: str, scope: str, kind: str) -> Path:
    host = validate_host_id(host)
    context = validate_context_id(context)
    suffix = {"alias": "aliases", "env": "exports", "function": "functions"}[kind]
    return generated_shell_assets_dir() / host / context / f"{scope}-{suffix}.sh"


def _rendered_asset_relative(scope: str, kind: str) -> str:
    base = {"alias": "aliases", "env": "exports", "function": "functions"}[kind]
    return f"{scope}-{base}.sh"


def _shell_quote(value: str) -> str:
    return shlex.quote(value)


def _render_env_value(value: str) -> str:
    stripped = value.strip()
    if not stripped:
        return "''"
    if len(stripped) >= 2 and stripped[0] == stripped[-1] and stripped[0] in {'"', "'"}:
        return stripped
    if "${" in stripped or "$(" in stripped or "`" in stripped:
        return stripped
    if re.search(r"\$[A-Za-z_][A-Za-z0-9_]*", stripped):
        return stripped
    return _shell_quote(stripped)


def _secret_like(name: str) -> bool:
    return bool(SECRET_NAME_RE.search(name))


def _alias_entries() -> list[tuple[str, dict[str, Any]]]:
    data = load_aliases_manifest()
    return sorted(
        ((data.get("aliases", {}) or {}).items()),
        key=lambda item: _entry_sort_key(item[0], item[1]),
    )


def _env_entries() -> list[tuple[str, dict[str, Any]]]:
    data = load_env_manifest()
    return sorted(
        ((data.get("env", {}) or {}).items()),
        key=lambda item: _entry_sort_key(item[0], item[1]),
    )


def _function_entries() -> list[tuple[str, dict[str, Any]]]:
    data = load_functions_manifest()
    return sorted(
        ((data.get("functions", {}) or {}).items()),
        key=lambda item: _entry_sort_key(item[0], item[1]),
    )


def alias_rows(
    host: str | None = None, context: str | None = None
) -> list[dict[str, Any]]:
    runtime = _resolve_runtime(host, context)
    rows: list[dict[str, Any]] = []
    for key, entry in _alias_entries():
        rows.append(
            {
                "key": key,
                "name": str(entry.get("name", "")),
                "value": str(entry.get("value", "")),
                "enabled": bool(entry.get("enabled", True)),
                "scope": str(entry.get("scope", "common")),
                "host": str(entry.get("host", "") or ""),
                "description": str(entry.get("description", "") or ""),
                "tags": list(entry.get("tags", []) or []),
                "order": int(entry.get("order", 50) or 50),
                "contexts": list(entry.get("contexts", []) or []),
                "exclude_contexts": list(entry.get("exclude_contexts", []) or []),
                "active_for_runtime": _entry_matches(
                    entry, runtime["host"], runtime["context"]
                ),
                "entry": deepcopy(entry),
            }
        )
    return rows


def env_rows(
    host: str | None = None, context: str | None = None
) -> list[dict[str, Any]]:
    runtime = _resolve_runtime(host, context)
    rows: list[dict[str, Any]] = []
    for key, entry in _env_entries():
        entry = deepcopy(entry)
        if _secret_like(str(entry.get("name", ""))) and not entry.get("secret_ref"):
            entry["value"] = "[redacted]"
            # Legacy metadata may have been derived from the plaintext.
            entry["tags"] = []
            entry["description"] = ""
        rows.append(
            {
                "key": key,
                "name": str(entry.get("name", "")),
                "is_secret": bool(entry.get("secret_ref")),
                "secret_ref": str(entry.get("secret_ref", "") or ""),
                "value": "" if entry.get("secret_ref") else str(entry.get("value", "")),
                "enabled": bool(entry.get("enabled", True)),
                "scope": str(entry.get("scope", "common")),
                "host": str(entry.get("host", "") or ""),
                "description": str(entry.get("description", "") or ""),
                "tags": list(entry.get("tags", []) or []),
                "order": int(entry.get("order", 50) or 50),
                "contexts": list(entry.get("contexts", []) or []),
                "exclude_contexts": list(entry.get("exclude_contexts", []) or []),
                "active_for_runtime": _entry_matches(
                    entry, runtime["host"], runtime["context"]
                ),
                "entry": deepcopy(entry),
            }
        )
    return rows


def function_rows(
    host: str | None = None, context: str | None = None
) -> list[dict[str, Any]]:
    runtime = _resolve_runtime(host, context)
    rows: list[dict[str, Any]] = []
    for key, entry in _function_entries():
        rows.append(
            {
                "key": key,
                "name": str(entry.get("name", "")),
                "body": str(entry.get("body", "")),
                "enabled": bool(entry.get("enabled", True)),
                "scope": str(entry.get("scope", "common")),
                "host": str(entry.get("host", "") or ""),
                "description": str(entry.get("description", "") or ""),
                "tags": list(entry.get("tags", []) or []),
                "order": int(entry.get("order", 50) or 50),
                "contexts": list(entry.get("contexts", []) or []),
                "exclude_contexts": list(entry.get("exclude_contexts", []) or []),
                "style": str(entry.get("style", "block") or "block"),
                "active_for_runtime": _entry_matches(
                    entry, runtime["host"], runtime["context"]
                ),
                "entry": deepcopy(entry),
            }
        )
    return rows


def _render_alias_lines(
    entries: list[tuple[str, dict[str, Any]]], host: str, context: str, scope: str
) -> list[str]:
    lines = ["# Generated by dotcli. Do not edit.", ""]
    for _, entry in entries:
        if str(entry.get("scope", "common")) != scope:
            continue
        if not _entry_matches(entry, host, context):
            continue
        lines.append(f"alias {entry['name']}={entry['value']}")
    return lines + [""]


def _render_env_lines(
    entries: list[tuple[str, dict[str, Any]]],
    host: str,
    context: str,
    scope: str,
    secrets: dict[str, str],
    *,
    allow_missing_secrets: bool = False,
    redact_secrets: bool = False,
) -> list[str]:
    lines = ["# Generated by dotcli. Do not edit.", ""]
    for _, entry in entries:
        if str(entry.get("scope", "common")) != scope:
            continue
        if not _entry_matches(entry, host, context):
            continue
        name = str(entry["name"])
        if entry.get("secret_ref"):
            secret_ref = str(entry["secret_ref"])
            if redact_secrets:
                rendered_value = _shell_quote("[redacted]")
            else:
                if secret_ref not in secrets:
                    if allow_missing_secrets:
                        continue
                    raise ValueError(
                        f"Missing secret value for secret_ref '{secret_ref}' ({name})"
                    )
                rendered_value = _shell_quote(secrets[secret_ref])
        elif _secret_like(name):
            if not redact_secrets:
                raise ValueError(
                    "Convert secret-like plaintext entries before rendering."
                )
            rendered_value = _shell_quote("[redacted]")
        else:
            rendered_value = _render_env_value(str(entry.get("value", "")))
        prefix = "export " if bool(entry.get("export", True)) else ""
        assignment = f"{prefix}{name}={rendered_value}"
        if entry.get("secret_ref") and not redact_secrets:
            # Zsh reads the assignment from the private file. The conditional
            # is evaluated before any secret is expanded by xtrace.
            lines.extend(
                [
                    "if [[ -o xtrace ]]; then",
                    "  unsetopt xtrace",
                    f"  {assignment}",
                    "  setopt xtrace",
                    "else",
                    f"  {assignment}",
                    "fi",
                ]
            )
        else:
            lines.append(assignment)
    return lines + [""]


def _render_function_lines(
    entries: list[tuple[str, dict[str, Any]]], host: str, context: str, scope: str
) -> list[str]:
    lines = ["# Generated by dotcli. Do not edit.", ""]
    for _, entry in entries:
        if str(entry.get("scope", "common")) != scope:
            continue
        if not _entry_matches(entry, host, context):
            continue
        name = str(entry["name"])
        body = str(entry.get("body", "")).rstrip()
        style = str(entry.get("style", "block") or "block")
        if style == "inline" and "\n" not in body:
            lines.append(f"{name}() {{ {body} }}")
        else:
            lines.append(f"{name}() {{")
            if body:
                for line in body.splitlines():
                    lines.append(f"  {line}" if line else "")
            lines.append("}")
        lines.append("")
    return lines


def render_shell_assets(
    host: str, context: str, *, write: bool = True, only_changed: bool = False
) -> dict[str, str]:
    host = validate_host_id(host)
    context = validate_context_id(context)
    alias_entries = _alias_entries()
    env_entries = _env_entries()
    function_entries = _function_entries()
    secrets: dict[str, str] = {}
    if write and any(entry.get("secret_ref") for _, entry in env_entries):
        secrets = load_env_secrets()
    outputs: dict[str, str] = {}
    for scope in SUPPORTED_SCOPES:
        outputs[_rendered_asset_relative(scope, "alias")] = (
            "\n".join(_render_alias_lines(alias_entries, host, context, scope)).rstrip()
            + "\n"
        )
        outputs[_rendered_asset_relative(scope, "env")] = (
            "\n".join(
                _render_env_lines(
                    env_entries,
                    host,
                    context,
                    scope,
                    secrets,
                    redact_secrets=True,
                )
            ).rstrip()
            + "\n"
        )
        outputs[_rendered_asset_relative(scope, "function")] = (
            "\n".join(
                _render_function_lines(function_entries, host, context, scope)
            ).rstrip()
            + "\n"
        )
    if write:
        targets: list[Path] = []
        resolved: list[tuple[Path, str]] = []
        for relative_name, content in outputs.items():
            scope, file_name = relative_name.rsplit("-", 1)
            kind = (
                "alias"
                if "aliases" in file_name
                else "env" if "exports" in file_name else "function"
            )
            target = _generated_asset_file(host, context, scope, kind)
            targets.append(target)
            if kind == "env":
                content = (
                    "\n".join(
                        _render_env_lines(env_entries, host, context, scope, secrets)
                    ).rstrip()
                    + "\n"
                )
            resolved.append((target, content))
        with FilesystemTransaction(transaction_roots(targets)) as transaction:
            for target, content in resolved:
                root = generated_shell_assets_dir()
                for directory in (root, root / host, root / host / context):
                    ensure_transaction_directory(directory)
                    fd = os.open(
                        directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
                    )
                    try:
                        info = os.fstat(fd)
                        if info.st_uid != os.geteuid() or not stat.S_ISDIR(
                            info.st_mode
                        ):
                            raise ValueError("Unsafe generated assets directory.")
                        if stat.S_IMODE(info.st_mode) != 0o700:
                            os.fchmod(fd, 0o700)
                    finally:
                        os.close(fd)
                # Atomically publish private files. mkstemp starts at 0600;
                # never carry forward an insecure mode from a previous render.
                from .config_io import text_matches

                if not only_changed or not text_matches(target, content, mode=0o600):
                    atomic_write_text(target, content, mode=0o600)
            transaction.commit()
    return outputs


def _stub_content(scope: str, kind: str, leftovers: str) -> str:
    rel_name = _rendered_asset_relative(scope, kind)
    unmanaged = leftovers.strip("\n")
    lines = ["# Managed by dotcli. Do not edit managed entries here."]
    root_line = '_dotcli_shell_assets_root="${XDG_CONFIG_HOME:-$HOME/.config}/dotcli/generated/shell-assets/${DOTCLI_CURRENT_HOST:-unknown}/${DOTCLI_CURRENT_CONTEXT:-user}"'

    def source_generated(relative_name: str, *, indent: str = "") -> None:
        lines.append(
            f'{indent}[[ -r "$_dotcli_shell_assets_root/{relative_name}" ]] && source "$_dotcli_shell_assets_root/{relative_name}"'
        )

    if scope == "common":
        lines.append(root_line)
        if kind == "alias":
            source_generated(_rendered_asset_relative("common", "function"))
            source_generated(_rendered_asset_relative("common", "alias"))
            lines.append(
                'if [[ "${DOTCLI_CURRENT_HOST:-}" != "termux" && "${DOTCLI_CURRENT_HOST:-}" != "termux_root" ]]; then'
            )
            source_generated(
                _rendered_asset_relative(PC_COMMON_SCOPE, "function"), indent="  "
            )
            source_generated(
                _rendered_asset_relative(PC_COMMON_SCOPE, "alias"), indent="  "
            )
            lines.append("fi")
        elif kind == "env":
            source_generated(_rendered_asset_relative("common", "env"))
            lines.append(
                'if [[ "${DOTCLI_CURRENT_HOST:-}" != "termux" && "${DOTCLI_CURRENT_HOST:-}" != "termux_root" ]]; then'
            )
            source_generated(
                _rendered_asset_relative(PC_COMMON_SCOPE, "function"), indent="  "
            )
            source_generated(
                _rendered_asset_relative(PC_COMMON_SCOPE, "env"), indent="  "
            )
            lines.append("fi")
        else:
            source_generated(_rendered_asset_relative("common", "function"))
            lines.append(
                'if [[ "${DOTCLI_CURRENT_HOST:-}" != "termux" && "${DOTCLI_CURRENT_HOST:-}" != "termux_root" ]]; then'
            )
            source_generated(
                _rendered_asset_relative(PC_COMMON_SCOPE, "function"), indent="  "
            )
            lines.append("fi")
        lines.append("unset _dotcli_shell_assets_root")
    else:
        lines.append(root_line)
        if kind == "alias":
            source_generated(_rendered_asset_relative(scope, "function"))
        source_generated(rel_name)
        lines.append("unset _dotcli_shell_assets_root")
    if unmanaged:
        lines.extend(["", "# Unmanaged content below.", unmanaged])
    else:
        lines.extend(["", "# No unmanaged content."])
    return "\n".join(lines).rstrip() + "\n"


def _shell_brace_delta(
    line: str,
    *,
    parameter_depth: int = 0,
    quote: str | None = None,
) -> tuple[int, int, str | None]:
    """Count structural braces while ignoring quotes, comments, and ${...}."""
    delta = 0
    escaped = False
    index = 0
    while index < len(line):
        char = line[index]
        if escaped:
            escaped = False
            index += 1
            continue
        if quote == "'":
            if char == "'":
                quote = None
            index += 1
            continue
        if quote == '"':
            if char == "\\":
                escaped = True
            elif char == '"':
                quote = None
            index += 1
            continue
        if char == "#" and parameter_depth == 0:
            break
        if char == "'":
            quote = "'"
            index += 1
            continue
        if char == '"':
            quote = '"'
            index += 1
            continue
        if char == "\\":
            escaped = True
            index += 1
            continue
        if char == "$" and index + 1 < len(line) and line[index + 1] == "{":
            parameter_depth += 1
            index += 2
            continue
        if parameter_depth:
            if char == "{":
                parameter_depth += 1
            elif char == "}":
                parameter_depth -= 1
            index += 1
            continue
        if char == "{":
            delta += 1
        elif char == "}":
            delta -= 1
        index += 1
    return delta, parameter_depth, quote


def _consume_function_block(lines: list[str], start: int) -> tuple[list[str], int]:
    depth = 0
    parameter_depth = 0
    quote: str | None = None
    block: list[str] = []
    index = start
    while index < len(lines):
        current = lines[index]
        block.append(current)
        delta, parameter_depth, quote = _shell_brace_delta(
            current,
            parameter_depth=parameter_depth,
            quote=quote,
        )
        depth += delta
        index += 1
        if depth <= 0 and block and quote is None and parameter_depth == 0:
            break
    if depth != 0 or parameter_depth != 0 or quote is not None:
        raise ValueError(f"unterminated shell function beginning at line {start + 1}")
    return block, index


def _function_body(block: list[str]) -> str:
    if not block:
        return ""
    if len(block) == 1:
        text = block[0]
        start = text.find("{")
        end = text.rfind("}")
        return text[start + 1 : end].strip() if start >= 0 and end > start else ""
    return "\n".join(block[1:-1]).rstrip()


def _parse_alias_file(
    path: Path,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str]:
    text = _strip_managed_stub(
        path.read_text(encoding="utf-8") if path.exists() else ""
    )
    aliases: list[dict[str, Any]] = []
    functions: list[dict[str, Any]] = []
    leftovers: list[str] = []
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        match = re.match(r"^\s*alias\s+([A-Za-z_][A-Za-z0-9_]*)=(.+)$", line)
        if match:
            aliases.append({"name": match.group(1), "value": match.group(2).strip()})
            index += 1
            continue
        fn_match = FUNCTION_START_RE.match(line)
        if fn_match:
            name = fn_match.group(1)
            block, index = _consume_function_block(lines, index)
            functions.append({"name": name, "body": _function_body(block)})
            continue
        leftovers.append(line)
        index += 1
    return (
        aliases,
        functions,
        "\n".join(leftovers).strip()
        + ("\n" if any(line.strip() for line in leftovers) else ""),
    )


def _parse_env_file(path: Path) -> tuple[list[dict[str, Any]], str]:
    text = _strip_managed_stub(
        path.read_text(encoding="utf-8") if path.exists() else ""
    )
    entries: list[dict[str, Any]] = []
    leftovers: list[str] = []
    for line in text.splitlines():
        match = re.match(r"^\s*export\s+([A-Za-z_][A-Za-z0-9_]*)=(.+)$", line)
        if match:
            entries.append(
                {
                    "name": match.group(1),
                    "value": match.group(2).strip(),
                    "raw": line,
                }
            )
        else:
            leftovers.append(line)
    return entries, "\n".join(leftovers).strip() + (
        "\n" if any(line.strip() for line in leftovers) else ""
    )


def _parse_function_file(path: Path) -> tuple[list[dict[str, Any]], str]:
    text = _strip_managed_stub(
        path.read_text(encoding="utf-8") if path.exists() else ""
    )
    functions: list[dict[str, Any]] = []
    leftovers: list[str] = []
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        fn_match = FUNCTION_START_RE.match(line)
        if not fn_match:
            leftovers.append(line)
            index += 1
            continue
        name = fn_match.group(1)
        block, index = _consume_function_block(lines, index)
        functions.append({"name": name, "body": _function_body(block)})
    return functions, "\n".join(leftovers).strip() + (
        "\n" if any(line.strip() for line in leftovers) else ""
    )


def _derive_tags(
    name: str, scope: str, host: str | None = None, body: str = ""
) -> list[str]:
    tags = [scope]
    if host:
        tags.append(host)
    lowered = f"{name} {body}".lower()
    for candidate in (
        "git",
        "media",
        "network",
        "termux",
        "crypto",
        "sync",
        "video",
        "archive",
        "python",
        "bash",
        "zsh",
    ):
        if candidate in lowered:
            tags.append(candidate)
    return sorted(dict.fromkeys(tags))


def _strip_managed_stub(text: str) -> str:
    current = text
    while current.lstrip().startswith(MANAGED_STUB_HEADER):
        lines = current.splitlines()
        try:
            marker_index = lines.index("# Unmanaged content below.")
        except ValueError:
            return ""
        current = "\n".join(lines[marker_index + 1 :]).lstrip("\n")
    return current


def _default_description(
    kind: str, name: str, scope: str, host: str | None = None
) -> str:
    location = scope if scope in {"common", PC_COMMON_SCOPE} else f"host:{host}"
    return f"{kind} {name} ({location})"


def _migration_equivalent(
    kind: str,
    existing: dict[str, Any],
    candidate: dict[str, Any],
    *,
    secrets: dict[str, str] | None = None,
) -> bool:
    common_fields = ("name", "scope", "host")
    if any(
        str(existing.get(field, "") or "") != str(candidate.get(field, "") or "")
        for field in common_fields
    ):
        return False
    if kind == "alias":
        return str(existing.get("value", "")) == str(candidate.get("value", ""))
    if kind == "function":
        return (
            str(existing.get("body", "")).strip()
            == str(candidate.get("body", "")).strip()
        )
    if bool(existing.get("export", True)) != bool(candidate.get("export", True)):
        return False
    existing_ref = str(existing.get("secret_ref", "") or "")
    candidate_ref = str(candidate.get("secret_ref", "") or "")
    if existing_ref or candidate_ref:
        if not existing_ref or not candidate_ref:
            return False
        values = secrets or {}
        return values.get(existing_ref) == values.get(candidate_ref)
    return (
        str(existing.get("value", "")).strip()
        == str(candidate.get("value", "")).strip()
    )


def _merge_migrated_entry(
    section: dict[str, Any],
    key: str,
    candidate: dict[str, Any],
    *,
    kind: str,
    secrets: dict[str, str] | None = None,
) -> bool:
    existing = section.get(key)
    if existing is None:
        section[key] = candidate
        return True
    if not isinstance(existing, dict) or not _migration_equivalent(
        kind, existing, candidate, secrets=secrets
    ):
        raise ValueError(
            f"migration conflict for {kind} '{key}': existing manifest value differs"
        )
    return False


def migrate_shell_assets() -> dict[str, Any]:
    aliases_data = load_aliases_manifest()
    env_data = load_env_manifest()
    functions_data = load_functions_manifest()
    aliases_section = aliases_data.setdefault("aliases", {})
    env_section = env_data.setdefault("env", {})
    functions_section = functions_data.setdefault("functions", {})

    secret_target = env_secrets_file()
    # Existing encrypted state must be readable before any source file is rewritten.
    secrets: dict[str, str] = load_env_secrets() if secret_target.exists() else {}
    can_import_secrets = (
        _secret_passphrase_available() or _interactive_secret_prompt_available()
    )

    hosts = [
        path.name
        for path in runtime_path("dotfiles", DOTFILES_DIR).iterdir()
        if path.is_dir()
        and (path / "home_sourcing").exists()
        and path.name not in {"common", "bin"}
    ]
    imported = {"aliases": 0, "env": 0, "functions": 0, "secret_refs": 0}
    planned_rewrites: dict[Path, str] = {}

    scopes = [("common", None), (PC_COMMON_SCOPE, None)] + [
        ("host", host) for host in sorted(hosts)
    ]
    for scope, host in scopes:
        alias_file = _source_file_for("alias", scope, host)
        env_file_path = _source_file_for("env", scope, host)
        function_file = _source_file_for("function", scope, host)
        parsed_aliases, alias_functions, alias_leftovers = _parse_alias_file(alias_file)
        parsed_env, env_leftovers = _parse_env_file(env_file_path)
        parsed_functions, function_leftovers = _parse_function_file(function_file)

        for order, alias in enumerate(parsed_aliases, start=10):
            key = _entry_key(alias["name"], scope, host)
            record: dict[str, Any] = {
                "enabled": True,
                "scope": scope,
                "name": alias["name"],
                "value": alias["value"],
                "description": _default_description(
                    "alias", alias["name"], scope, host
                ),
                "tags": _derive_tags(alias["name"], scope, host, alias["value"]),
                "order": order,
            }
            if host:
                record["host"] = host
            if _merge_migrated_entry(aliases_section, key, record, kind="alias"):
                imported["aliases"] += 1

        preserved_secret_lines: list[str] = []
        for order, env_entry in enumerate(parsed_env, start=10):
            key = _entry_key(env_entry["name"], scope, host)
            record: dict[str, Any] = {
                "enabled": True,
                "scope": scope,
                "name": env_entry["name"],
                "description": _default_description(
                    "env", env_entry["name"], scope, host
                ),
                "tags": _derive_tags(
                    env_entry["name"],
                    scope,
                    host,
                    "" if _secret_like(env_entry["name"]) else env_entry["value"],
                ),
                "order": order,
                "export": True,
            }
            if host:
                record["host"] = host
            if _secret_like(env_entry["name"]):
                if not can_import_secrets:
                    preserved_secret_lines.append(str(env_entry.get("raw", "")))
                    continue
                secret_ref = key.lower()
                owners = _secret_ref_owners(env_data).get(secret_ref, [])
                if any(owner != key for owner in owners):
                    raise ValueError(f"secret_ref '{secret_ref}' is already owned")
                record["secret_ref"] = secret_ref
                secrets[secret_ref] = env_entry["value"].strip("'\"")
                imported["secret_refs"] += 1
            else:
                record["value"] = env_entry["value"].strip()
            if _merge_migrated_entry(
                env_section, key, record, kind="env", secrets=secrets
            ):
                imported["env"] += 1

        if preserved_secret_lines:
            preserved = "\n".join(line for line in preserved_secret_lines if line)
            if preserved:
                env_leftovers = (
                    env_leftovers.rstrip() + "\n" + preserved + "\n"
                ).lstrip("\n")

        combined_functions = parsed_functions + alias_functions
        for order, fn in enumerate(combined_functions, start=10):
            key = _entry_key(fn["name"], scope, host)
            record = {
                "enabled": True,
                "scope": scope,
                "name": fn["name"],
                "body": fn["body"],
                "style": "block",
                "shell": "zsh",
                "description": _default_description(
                    "function", fn["name"], scope, host
                ),
                "tags": _derive_tags(fn["name"], scope, host, fn["body"]),
                "order": order,
            }
            if host:
                record["host"] = host
            if _merge_migrated_entry(functions_section, key, record, kind="function"):
                imported["functions"] += 1

        planned_rewrites[alias_file] = _stub_content(scope, "alias", alias_leftovers)
        planned_rewrites[env_file_path] = _stub_content(scope, "env", env_leftovers)
        planned_rewrites[function_file] = _stub_content(
            scope, "function", function_leftovers
        )

    # Validate every staged manifest before touching any live file.
    validate_aliases_config(aliases_data, aliases_file())
    validate_env_config(env_data, env_file())
    validate_functions_config(functions_data, functions_file())
    if secrets:
        validate_env_secrets_config({"secrets": secrets}, secret_target)

    transaction_paths = [
        aliases_file(),
        env_file(),
        functions_file(),
        secret_target,
        *planned_rewrites.keys(),
    ]
    with FilesystemTransaction(transaction_paths) as transaction:
        if secrets and can_import_secrets:
            save_env_secrets(secrets)
        save_aliases_manifest(aliases_data)
        save_env_manifest(env_data)
        save_functions_manifest(functions_data)
        for path, content in planned_rewrites.items():
            ensure_transaction_directory(path.parent)
            atomic_write_text(path, content)
        transaction.commit()

    return {"imported": imported, "changed_files": list(planned_rewrites)}


def _find_entry(kind: str, key_or_name: str) -> tuple[str, dict[str, Any]]:
    data = _load_manifest_for_kind(kind)
    section_name = _manifest_section(kind)
    section = data.setdefault(section_name, {})
    if key_or_name in section and isinstance(section[key_or_name], dict):
        return key_or_name, section[key_or_name]
    matches = [
        (key, entry)
        for key, entry in section.items()
        if isinstance(entry, dict) and str(entry.get("name", "")) == key_or_name
    ]
    if not matches:
        raise ValueError(f"{kind} '{key_or_name}' not found")
    if len(matches) > 1:
        raise ValueError(f"{kind} '{key_or_name}' is ambiguous")
    return matches[0]


def show_shell_asset(kind: str, key_or_name: str) -> dict[str, Any]:
    key, entry = _find_entry(kind, key_or_name)
    entry = deepcopy(entry)
    if (
        kind == "env"
        and _secret_like(str(entry.get("name", "")))
        and not entry.get("secret_ref")
    ):
        entry["value"] = "[redacted]"
    return {"key": key, "entry": entry}


def shell_asset_editor_state(kind: str, key_or_name: str) -> dict[str, Any]:
    key, entry = _find_entry(kind, key_or_name)
    if kind == "alias":
        content = str(entry.get("value", ""))
        suffix = ".alias"
    elif kind == "env":
        suffix = ".env"
        if entry.get("secret_ref"):
            # An editor may write swap or backup files. Replace secret values
            # through a hidden prompt, never a plaintext editor buffer.
            content = ""
        elif _secret_like(str(entry.get("name", ""))):
            content = ""
        else:
            content = str(entry.get("value", ""))
    else:
        content = str(entry.get("body", ""))
        suffix = ".zsh"
    return {
        "key": key,
        "name": str(entry.get("name", key)),
        "content": content,
        "suffix": suffix,
        "is_secret": kind == "env"
        and (bool(entry.get("secret_ref")) or _secret_like(str(entry.get("name", "")))),
        "secret_ref": str(entry.get("secret_ref", "") or ""),
    }


def update_shell_asset_content(
    kind: str, key_or_name: str, content: str
) -> dict[str, Any]:
    data = _load_manifest_for_kind(kind)
    key, entry = _find_entry(kind, key_or_name)
    if kind == "alias":
        entry["value"] = content
    elif kind == "env":
        if entry.get("secret_ref") or _secret_like(str(entry.get("name", ""))):
            secret_ref = str(entry.get("secret_ref") or key.lower())
            with mutation_scope([env_file(), env_secrets_file()]):
                owners = _secret_ref_owners(data).get(secret_ref, [])
                if any(owner != key for owner in owners):
                    raise ValueError("Secret reference is already owned.")
                secrets = _load_secret_store_for_mutation()
                secrets[secret_ref] = content
                entry.pop("value", None)
                entry["secret_ref"] = secret_ref
                data["env"][key] = entry
                save_env_secrets(secrets)
                _save_manifest_for_kind(kind, data)
            return {"key": key, "name": str(entry.get("name", key))}
        entry["value"] = content
    else:
        entry["body"] = content
    data[_manifest_section(kind)][key] = entry
    _save_manifest_for_kind(kind, data)
    return {"key": key, "name": str(entry.get("name", key))}


def add_shell_asset(
    kind: str,
    name: str,
    *,
    value: str = "",
    body: str = "",
    scope: str = "common",
    host: str | None = None,
    description: str = "",
    tags: list[str] | None = None,
    contexts: list[str] | None = None,
    export: bool = True,
    secret: bool = False,
    secret_ref: str | None = None,
) -> dict[str, Any]:
    data = _load_manifest_for_kind(kind)
    section_name = _manifest_section(kind)
    section = data.setdefault(section_name, {})
    scope = str(scope or "").strip()
    if scope not in VALID_SCOPES:
        raise ValueError(f"scope must be one of: {', '.join(sorted(VALID_SCOPES))}")
    if scope == "host" and not host:
        host = get_host()
    key = _entry_key(name, scope, host)
    if key in section:
        raise ValueError(f"{kind} '{key}' already exists")
    entry: dict[str, Any] = {
        "enabled": True,
        "scope": scope,
        "name": name,
        "description": description or _default_description(kind, name, scope, host),
        "tags": list(
            tags
            or _derive_tags(
                name, scope, host, "" if kind == "env" and secret else value or body
            )
        ),
        "order": 50,
    }
    if host:
        entry["host"] = host
    if contexts:
        entry["contexts"] = list(contexts)
    if kind == "alias":
        entry["value"] = value
    elif kind == "env":
        entry["export"] = bool(export)
        if _secret_like(name) and not secret:
            raise ValueError(
                "Secret-like environment values require encrypted storage."
            )
        if secret:
            ref = str(secret_ref or key.lower()).strip()
            if not ref:
                raise ValueError("secret_ref cannot be empty")
            owners = _secret_ref_owners(data)
            if ref in owners:
                raise ValueError(
                    f"secret_ref '{ref}' is already owned by {', '.join(owners[ref])}"
                )
            secrets = _load_secret_store_for_mutation()
            entry["secret_ref"] = ref
            secrets[ref] = value
            section[key] = entry
            with FilesystemTransaction([env_file(), env_secrets_file()]) as transaction:
                save_env_secrets(secrets)
                _save_manifest_for_kind(kind, data)
                transaction.commit()
            return {"key": key, "name": name}
        entry["value"] = value
    else:
        entry["body"] = body
        entry["style"] = "block"
        entry["shell"] = "zsh"
    section[key] = entry
    _save_manifest_for_kind(kind, data)
    return {"key": key, "name": name}


def remove_shell_asset(kind: str, key_or_name: str) -> dict[str, Any]:
    data = _load_manifest_for_kind(kind)
    key, entry = _find_entry(kind, key_or_name)
    data[_manifest_section(kind)].pop(key, None)
    if kind == "env" and entry.get("secret_ref"):
        secret_ref = str(entry.get("secret_ref"))
        secrets = _load_secret_store_for_mutation()
        remaining_owners = _secret_ref_owners(data).get(secret_ref, [])
        if not remaining_owners:
            secrets.pop(secret_ref, None)
        with FilesystemTransaction([env_file(), env_secrets_file()]) as transaction:
            save_env_secrets(secrets)
            _save_manifest_for_kind(kind, data)
            transaction.commit()
    else:
        _save_manifest_for_kind(kind, data)
    return {"key": key, "name": str(entry.get("name", key))}


def rename_shell_asset(kind: str, key_or_name: str, new_name: str) -> dict[str, Any]:
    data = _load_manifest_for_kind(kind)
    section_name = _manifest_section(kind)
    section = data[section_name]
    key, entry = _find_entry(kind, key_or_name)
    scope = str(entry.get("scope", "common"))
    host = str(entry.get("host", "") or "") or None
    new_key = _entry_key(new_name, scope, host)
    if new_key in section and new_key != key:
        raise ValueError(f"{kind} '{new_name}' already exists")
    section.pop(key)
    entry["name"] = new_name
    section[new_key] = entry
    _save_manifest_for_kind(kind, data)
    return {"key": new_key, "name": new_name}


def move_shell_asset(
    kind: str, key_or_name: str, *, scope: str, host: str | None = None
) -> dict[str, Any]:
    data = _load_manifest_for_kind(kind)
    section_name = _manifest_section(kind)
    section = data[section_name]
    key, entry = _find_entry(kind, key_or_name)
    old_name = str(entry.get("name", key))
    scope = str(scope or "").strip()
    if scope not in VALID_SCOPES:
        raise ValueError(f"scope must be one of: {', '.join(sorted(VALID_SCOPES))}")
    if scope == "host" and not host:
        host = get_host()
    new_key = _entry_key(old_name, scope, host)
    if new_key in section and new_key != key:
        raise ValueError(f"{kind} target key '{new_key}' already exists")
    section.pop(key)
    entry["scope"] = scope
    if host:
        entry["host"] = host
    else:
        entry.pop("host", None)
    section[new_key] = entry
    _save_manifest_for_kind(kind, data)
    return {"key": new_key, "name": old_name}


def set_shell_asset_enabled(
    kind: str, key_or_name: str, *, enabled: bool | None = None, toggle: bool = False
) -> dict[str, Any]:
    data = _load_manifest_for_kind(kind)
    key, entry = _find_entry(kind, key_or_name)
    current = bool(entry.get("enabled", True))
    entry["enabled"] = (not current) if toggle else bool(enabled)
    data[_manifest_section(kind)][key] = entry
    _save_manifest_for_kind(kind, data)
    return {
        "key": key,
        "name": str(entry.get("name", key)),
        "enabled": bool(entry["enabled"]),
    }


def shell_asset_names(kind: str) -> list[str]:
    rows = {"alias": alias_rows, "env": env_rows, "function": function_rows}[kind]()
    return sorted({str(row["name"]) for row in rows})


def shell_asset_tags(kind: str) -> list[str]:
    rows = {"alias": alias_rows, "env": env_rows, "function": function_rows}[kind]()
    tags: set[str] = set()
    for row in rows:
        tags.update(str(tag) for tag in row.get("tags", []))
    return sorted(tags)


def _inventory_for_kind(kind: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    scopes = [("common", None), (PC_COMMON_SCOPE, None)] + [
        ("host", path.name)
        for path in runtime_path("dotfiles", DOTFILES_DIR).iterdir()
        if path.is_dir()
        and (path / "home_sourcing").exists()
        and path.name not in {"common", "bin"}
    ]
    for scope, host in scopes:
        path = _source_file_for(kind, scope, host)
        if not path.exists():
            continue
        if kind == "alias":
            _, _, leftovers = _parse_alias_file(path)
        elif kind == "env":
            _, leftovers = _parse_env_file(path)
        else:
            _, leftovers = _parse_function_file(path)
        if leftovers.strip():
            rows.append(
                {
                    "scope": scope,
                    "host": host or "",
                    "path": path,
                    "kind": "unmanaged-shell-block",
                    "leftover": (
                        "[unmanaged environment block withheld]"
                        if kind == "env"
                        else leftovers.strip()
                    ),
                }
            )
    return rows


def alias_inventory() -> list[dict[str, Any]]:
    return _inventory_for_kind("alias")


def env_inventory() -> list[dict[str, Any]]:
    return _inventory_for_kind("env")


def function_inventory() -> list[dict[str, Any]]:
    return _inventory_for_kind("function")


def alias_doctor(
    host: str | None = None, context: str | None = None
) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    seen: dict[str, list[str]] = {}
    for row in alias_rows(host, context):
        problems: list[str] = []
        if not SHELL_NAME_RE.match(row["name"]):
            problems.append("invalid alias name")
        seen.setdefault(row["name"], []).append(row["key"])
        issues.append(
            {
                "name": row["name"],
                "scope": row["scope"],
                "host": row["host"],
                "problems": problems,
            }
        )
    for name, keys in seen.items():
        if len(keys) > 1:
            for issue in issues:
                if issue["name"] == name:
                    issue["problems"].append("duplicate alias name")
    return issues


def env_doctor(
    host: str | None = None, context: str | None = None
) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    secrets: dict[str, str] = {}
    secret_error = ""
    try:
        if env_secrets_file().exists():
            secrets = load_env_secrets()
    except ValueError as exc:
        secret_error = str(exc)
    seen: dict[str, list[str]] = {}
    for row in env_rows(host, context):
        problems: list[str] = []
        if not SHELL_NAME_RE.match(row["name"]):
            problems.append("invalid variable name")
        if row["is_secret"] and secret_error:
            problems.append(secret_error)
        if row["is_secret"] and row["secret_ref"] not in secrets:
            problems.append("missing secret value")
        if (not row["is_secret"]) and _secret_like(row["name"]):
            problems.append("secret-looking variable stored in plaintext manifest")
        seen.setdefault(row["name"], []).append(row["key"])
        issues.append(
            {
                "name": row["name"],
                "scope": row["scope"],
                "host": row["host"],
                "secret": row["is_secret"],
                "problems": problems,
            }
        )
    for name, keys in seen.items():
        if len(keys) > 1:
            for issue in issues:
                if issue["name"] == name:
                    issue["problems"].append("duplicate env name")
    return issues


def function_doctor(
    host: str | None = None, context: str | None = None
) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    seen: dict[str, list[str]] = {}
    for row in function_rows(host, context):
        problems: list[str] = []
        if not SHELL_NAME_RE.match(row["name"]):
            problems.append("invalid function name")
        if not str(row["body"]).strip():
            problems.append("empty function body")
        seen.setdefault(row["name"], []).append(row["key"])
        issues.append(
            {
                "name": row["name"],
                "scope": row["scope"],
                "host": row["host"],
                "problems": problems,
            }
        )
    for name, keys in seen.items():
        if len(keys) > 1:
            for issue in issues:
                if issue["name"] == name:
                    issue["problems"].append("duplicate function name")
    return issues
