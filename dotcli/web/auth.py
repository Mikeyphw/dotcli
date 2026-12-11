"""Single-owner Web authentication with bounded, process-local sessions."""

from __future__ import annotations

import base64
import binascii
import hashlib
import os
import secrets
import threading
import time
from dataclasses import dataclass

SESSION_COOKIE_NAME = "dotcli_web_session"
SESSION_TTL_SECONDS = 8 * 60 * 60
MAX_SESSIONS = 128


def remote_enabled() -> bool:
    return os.environ.get("DOTCLI_WEB_ALLOW_REMOTE", "").strip().lower() in {
        "1",
        "true",
        "on",
        "yes",
    }


def configured_token() -> str:
    return os.environ.get("DOTCLI_WEB_AUTH_TOKEN", "").strip()


def _digest(value: str) -> bytes:
    return hashlib.sha256(value.encode("utf-8")).digest()


@dataclass(frozen=True)
class Session:
    csrf: str
    expires: float


class WebAuth:
    """Never persist credentials or session IDs; restart revokes all sessions.

    Once authentication has been required, removing its configuration is a
    refusal rather than silently enabling anonymous access in this process.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._sessions: dict[bytes, Session] = {}
        self._credential: bytes | None = None
        self._required = False
        with self._lock:
            self._refresh()

    def _refresh(self) -> bytes | None:
        token = configured_token()
        credential = _digest(token) if token else None
        if credential != self._credential:
            self._sessions.clear()
            self._credential = credential
        self._required = self._required or bool(credential) or remote_enabled()
        now = time.monotonic()
        for key, session in list(self._sessions.items()):
            if session.expires <= now:
                del self._sessions[key]
        return credential

    def required(self) -> bool:
        with self._lock:
            self._refresh()
            return self._required

    @staticmethod
    def _matches(value: str, expected: bytes) -> bool:
        return bool(value) and secrets.compare_digest(_digest(value), expected)

    def login(self, token: str, previous: str = "") -> tuple[str, Session] | None:
        with self._lock:
            credential = self._refresh()
            if credential is None or not self._matches(token, credential):
                return None
            if previous:
                self._sessions.pop(_digest(previous), None)
            if len(self._sessions) >= MAX_SESSIONS:
                self._sessions.pop(next(iter(self._sessions)))
            identifier = secrets.token_urlsafe(32)
            session = Session(
                secrets.token_urlsafe(24), time.monotonic() + SESSION_TTL_SECONDS
            )
            self._sessions[_digest(identifier)] = session
            return identifier, session

    def revoke(self, identifier: str) -> None:
        with self._lock:
            self._refresh()
            if identifier:
                self._sessions.pop(_digest(identifier), None)

    def authenticate(
        self, authorization: str, legacy_token: str, identifier: str
    ) -> tuple[bool, Session | None]:
        with self._lock:
            credential = self._refresh()
            if not self._required:
                return True, None
            if credential is None:
                return False, None
            # An explicit malformed/invalid credential must not fall back to a cookie.
            if authorization:
                scheme, separator, submitted = authorization.partition(" ")
                if not separator:
                    return False, None
                if scheme.lower() == "basic":
                    try:
                        username, separator, submitted = (
                            base64.b64decode(submitted, validate=True)
                            .decode("utf-8")
                            .partition(":")
                        )
                    except (ValueError, UnicodeError, binascii.Error):
                        return False, None
                    if username != "dotcli" or not separator:
                        return False, None
                elif scheme.lower() != "bearer":
                    return False, None
                return self._matches(submitted, credential), None
            if legacy_token:
                return self._matches(legacy_token, credential), None
            session = self._sessions.get(_digest(identifier)) if identifier else None
            return session is not None, session
