"""Versioned authenticated storage for managed environment secrets.

The historical file name remains stable so existing repositories, transactions
and sync mappings keep working. New writes use a distinct authenticated binary
format. Legacy OpenSSL CBC input is read-only until an authorized rewrite.
"""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAGIC = b"DOTCLI-SECRET\x02\x00"
LEGACY_MAGIC = b"Salted__"
SALT_SIZE = 16
NONCE_SIZE = 12
MAX_PLAINTEXT = 1024 * 1024
MAX_STORE = MAX_PLAINTEXT + 128


def read_ciphertext(path: Path) -> bytes | None:
    """Read only an owned, single-link regular file with a bounded size."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        from .config_revisions import observe_absence

        observe_absence(path)
        return None
    except OSError as exc:
        raise ValueError("Unsafe secret store; refusing to read.") from exc
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.geteuid()
            or info.st_nlink != 1
            or stat.S_IMODE(info.st_mode) & 0o022
            or not 0 < info.st_size <= MAX_STORE
        ):
            raise ValueError("Unsafe or oversized secret store.")
        raw = stream.read(MAX_STORE + 1)
        after = os.fstat(stream.fileno())
        if (
            len(raw) != info.st_size
            or len(raw) > MAX_STORE
            or (info.st_mtime_ns, info.st_ctime_ns)
            != (after.st_mtime_ns, after.st_ctime_ns)
        ):
            raise ValueError("Secret store changed during reading.")
    from .config_revisions import observe_existing_bytes

    observe_existing_bytes(path, info, raw)
    return raw


def store_format(raw: bytes | None) -> str:
    if raw is None:
        return "missing"
    if raw.startswith(MAGIC):
        return "v2"
    if raw.startswith(LEGACY_MAGIC):
        return "legacy-cbc"
    raise ValueError("Unrecognized secret store format; refusing downgrade.")


def _key(passphrase: str, salt: bytes) -> bytes:
    # Fixed, version-bound cost: an untrusted file cannot request expensive
    # parameters. 32 MiB is compatible with low-memory Termux devices.
    if not isinstance(passphrase, str) or not passphrase.strip():
        raise ValueError("A nonempty secret passphrase is required.")
    return Scrypt(salt=salt, length=32, n=2**15, r=8, p=3).derive(
        passphrase.encode("utf-8")
    )


def _validate(values: object) -> dict[str, str]:
    if not isinstance(values, dict) or any(
        not isinstance(k, str) or not k.strip() or not isinstance(v, str)
        for k, v in values.items()
    ):
        raise ValueError("Invalid secret store payload.")
    return values


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate secret store key.")
        result[key] = value
    return result


def encrypt(values: dict[str, str], passphrase: str) -> bytes:
    payload = json.dumps(
        {"secrets": _validate(values)},
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("ascii")
    if len(payload) > MAX_PLAINTEXT:
        raise ValueError("Secret store exceeds the supported size.")
    salt, nonce = os.urandom(SALT_SIZE), os.urandom(NONCE_SIZE)
    header = MAGIC + salt + nonce
    return header + AESGCM(_key(passphrase, salt)).encrypt(nonce, payload, header)


def decrypt(raw: bytes, passphrase: str) -> dict[str, str]:
    header_size = len(MAGIC) + SALT_SIZE + NONCE_SIZE
    if store_format(raw) != "v2" or not header_size + 16 <= len(raw) <= MAX_STORE:
        raise ValueError("Invalid v2 secret store envelope.")
    salt = raw[len(MAGIC) : len(MAGIC) + SALT_SIZE]
    nonce = raw[len(MAGIC) + SALT_SIZE : header_size]
    try:
        payload = AESGCM(_key(passphrase, salt)).decrypt(
            nonce, raw[header_size:], raw[:header_size]
        )
        if len(payload) > MAX_PLAINTEXT:
            raise ValueError("Oversized plaintext.")
        document = json.loads(payload, object_pairs_hook=_unique)
        if not isinstance(document, dict) or set(document) != {"secrets"}:
            raise ValueError("Invalid secret store document.")
        return _validate(document["secrets"])
    except (InvalidTag, UnicodeError, ValueError, TypeError, RecursionError):
        # Never expose decrypted bytes, parser excerpts or credential values.
        raise ValueError("Failed to decrypt authenticated secret store.") from None
