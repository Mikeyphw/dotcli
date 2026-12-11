"""Fail-closed HTTP boundary for the single-owner Web administration surface."""

from __future__ import annotations

import asyncio
import base64
import ipaddress
import os
import re
import time
from math import ceil
from threading import Lock
from urllib.parse import urlsplit

from dotcli.errors import ValidationError
from dotcli.runtime_context import prompted_secret
from dotcli.web.auth import configured_token, remote_enabled

LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
MAX_REQUEST_BODY = 64 * 1024
REQUEST_BODY_TIMEOUT_SECONDS = 10.0
SAFE_METHODS = frozenset({"GET", "HEAD"})
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
    "font-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none'; "
    "frame-ancestors 'none'; object-src 'none'"
)
_SECURITY_HEADERS = {
    "content-security-policy": CSP,
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
    "permissions-policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "cross-origin-resource-policy": "same-origin",
    "cache-control": "no-store",
}
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")


def _hostname(value: str) -> str:
    value = value.lower()
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        if len(value) > 253 or not all(_LABEL.fullmatch(x) for x in value.split(".")):
            raise ValueError("Invalid host name") from None
        return value
    if "%" in value:
        raise ValueError("IPv6 zone identifiers are unsupported")
    return str(address)


def _authority(value: str, scheme: str) -> tuple[str, int]:
    # Reject parser normalization, credentials, trailing separators, invalid ports,
    # ambiguous unbracketed IPv6 and encoded host names before URL parsing.
    if not value or any(c.isspace() or ord(c) < 32 for c in value):
        raise ValueError("Invalid authority")
    if any(c in value for c in "/\\?#@%,") or value.endswith(":"):
        raise ValueError("Invalid authority")
    # urlsplit accepts strings such as ``junk[::1]`` as a bracketed host.
    # Validate the authority grammar independently before trusting its result.
    grammar = (
        r"\[[0-9A-Fa-f:.]+\](?::[0-9]+)?"
        if value.startswith("[")
        else r"[A-Za-z0-9.-]+(?::[0-9]+)?"
    )
    if not re.fullmatch(grammar, value):
        raise ValueError("Invalid authority")
    parsed = urlsplit(f"{scheme}://{value}")
    if parsed.hostname is None or parsed.path or parsed.query or parsed.fragment:
        raise ValueError("Invalid authority")
    host = _hostname(parsed.hostname)
    port = parsed.port
    if port == 0:
        raise ValueError("Invalid port")
    return host, port if port is not None else (443 if scheme == "https" else 80)


def configured_hosts() -> frozenset[str]:
    hosts = set(LOCAL_HOSTS)
    raw = os.environ.get("DOTCLI_WEB_ALLOWED_HOSTS", "")
    if raw.strip():
        try:
            hosts.update(_hostname(item.strip()) for item in raw.split(","))
        except ValueError as exc:
            raise ValidationError(
                "DOTCLI_WEB_ALLOWED_HOSTS must contain exact host names or IP addresses (no ports or wildcards)."
            ) from exc
    return frozenset(hosts)


def trusted_proxy_ips() -> str:
    raw = os.environ.get("DOTCLI_WEB_TRUSTED_PROXY_IPS", "").strip()
    if not raw:
        return ""
    try:
        items = [str(ipaddress.ip_address(item.strip())) for item in raw.split(",")]
        if any("%" in item for item in items):
            raise ValueError("IPv6 zone identifiers are unsupported")
    except ValueError as exc:
        raise ValidationError(
            "DOTCLI_WEB_TRUSTED_PROXY_IPS requires exact proxy IP addresses; wildcards and networks are not allowed."
        ) from exc
    return ",".join(items)


def _local_peer(scope) -> bool:
    try:
        return ipaddress.ip_address(scope["client"][0]).is_loopback
    except (TypeError, KeyError, IndexError, ValueError):
        return False


def _origin(value: str, *, referer=False) -> tuple[str, str, int]:
    if not value or any(c.isspace() or ord(c) < 32 for c in value):
        raise ValueError("Invalid origin")
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Invalid origin")
    if parsed.fragment or (not referer and (parsed.path or parsed.query)):
        raise ValueError("Invalid origin")
    host, port = _authority(parsed.netloc, parsed.scheme)
    return parsed.scheme, host, port


def security_headers(scheme: str) -> dict[str, str]:
    headers = dict(_SECURITY_HEADERS)
    if scheme == "https":
        headers["strict-transport-security"] = "max-age=31536000"
    return headers


# Known process credentials and common explicitly labelled secret values are
# removed before Web error/history serialization. Never claim that arbitrary
# unlabelled command output can be classified as nonsecret by this filter.
_SECRET_PATTERN = r"(?:password|passwd|token|secret|api[_-]?key)"


def redact_web_text(value: object) -> str:
    text = str(value)
    credentials = {prompted_secret()} if prompted_secret() else set()
    for key in ("DOTCLI_SECRET_KEY", "DOTCLI_NEW_SECRET_KEY", "DOTCLI_WEB_AUTH_TOKEN"):
        credential = os.environ.get(key, "")
        if credential:
            credentials.add(credential)
            if key == "DOTCLI_WEB_AUTH_TOKEN" and credential.strip():
                credentials.add(credential.strip())
                credentials.add(
                    base64.b64encode(("dotcli:" + credential.strip()).encode()).decode()
                )
    for credential in sorted(credentials, key=len, reverse=True):
        text = text.replace(credential, "[redacted]")
    # Match quoted keys and consume escaped quotes within values.
    label = rf"(?:{_SECRET_PATTERN})[\"']?\s*[=:]\s*"
    text = re.sub(
        rf"(?is)({label})(\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')",
        r"\1[redacted]",
        text,
    )
    text = re.sub(rf"(?i)({label})([^\s&;]+)", r"\1[redacted]", text)
    return re.sub(
        r"(?i)(bearer\s+|basic\s+)([a-z0-9._~+/=-]{8,})", r"\1[redacted]", text
    )


class WebSecurityMiddleware:
    """Validate before auth, routing, form parsing or any administrative action."""

    def __init__(self, app, *, allowed_hosts):
        self.app = app
        self.allowed_hosts = allowed_hosts

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1008})
                return
            await self.app(scope, receive, send)
            return

        from starlette.responses import PlainTextResponse

        scheme = scope.get("scheme", "http")

        async def secure_send(message):
            if message["type"] == "http.response.start":
                headers = security_headers(scheme)
                message = dict(message)
                message["headers"] = [
                    (name, value)
                    for name, value in message.get("headers", [])
                    if name.decode("latin-1").lower() not in headers
                ] + [(k.encode(), v.encode()) for k, v in headers.items()]
            await send(message)

        async def refuse(status, message):
            await PlainTextResponse(message, status_code=status)(
                scope, receive, secure_send
            )

        fields = {}
        for key, value in scope.get("headers", []):
            fields.setdefault(key.lower(), []).append(value.decode("latin-1"))
        for key in (
            b"host",
            b"origin",
            b"referer",
            b"sec-fetch-site",
            b"authorization",
            b"x-dotcli-web-token",
            b"content-length",
            b"content-type",
            b"transfer-encoding",
        ):
            if len(fields.get(key, [])) > 1:
                await refuse(400, "Ambiguous request headers")
                return

        def get(key):
            return fields.get(key, [""])[0]

        try:
            if scheme not in {"http", "https"}:
                raise ValueError("Invalid scheme")
            host, port = _authority(get(b"host"), scheme)
            if host not in self.allowed_hosts:
                raise ValueError("Unknown host")
        except ValueError:
            await refuse(400, "Untrusted request host")
            return

        # The actual transport peer, not Host or a user-supplied forwarding
        # header, determines whether a loopback HTTP request is admissible.
        if host not in LOCAL_HOSTS or not _local_peer(scope):
            if not remote_enabled() or not configured_token():
                await refuse(403, "Remote Web access is not configured")
                return
            if scheme != "https":
                await refuse(403, "Remote Web access requires HTTPS")
                return

        try:
            if get(b"sec-fetch-site").lower() == "cross-site":
                raise ValueError("Cross-site request")
            expected = (scheme, host, port)
            if b"origin" in fields and _origin(get(b"origin")) != expected:
                raise ValueError("Cross-origin request")
            if (
                b"referer" in fields
                and _origin(get(b"referer"), referer=True) != expected
            ):
                raise ValueError("Cross-origin referer")
        except ValueError:
            await refuse(403, "Cross-origin Web request refused")
            return

        # No route accepts uploads. Buffer at most one bounded form before
        # handing it to Starlette, including chunked or lengthless requests.
        if scope.get("method") not in SAFE_METHODS:
            raw_length = get(b"content-length")
            if b"content-length" in fields and (
                not raw_length.isascii()
                or not raw_length.isdigit()
                or len(raw_length) > 12
            ):
                await refuse(400, "Invalid request length")
                return
            if raw_length and b"transfer-encoding" in fields:
                await refuse(400, "Ambiguous request framing")
                return
            length = int(raw_length) if raw_length else None
            if length is not None and length > MAX_REQUEST_BODY:
                await refuse(413, "Web request body exceeds limit")
                return
            data = bytearray()
            deadline = asyncio.get_running_loop().time() + REQUEST_BODY_TIMEOUT_SECONDS
            while True:
                remaining = deadline - asyncio.get_running_loop().time()
                if remaining <= 0:
                    await refuse(408, "Web request body timed out")
                    return
                try:
                    message = await asyncio.wait_for(receive(), timeout=remaining)
                except asyncio.TimeoutError:
                    await refuse(408, "Web request body timed out")
                    return
                if message["type"] == "http.disconnect":
                    return
                if message["type"] != "http.request":
                    await refuse(400, "Invalid request body")
                    return
                chunk = message.get("body", b"")
                if len(data) + len(chunk) > MAX_REQUEST_BODY:
                    await refuse(413, "Web request body exceeds limit")
                    return
                data.extend(chunk)
                if not message.get("more_body", False):
                    break
            if length is not None and len(data) != length:
                await refuse(400, "Request body length mismatch")
                return
            if data and get(b"content-type").split(";", 1)[0].strip().lower() not in {
                "application/x-www-form-urlencoded",
                "multipart/form-data",
            }:
                await refuse(415, "Unsupported Web request content type")
                return
            pending = True
            original_receive = receive

            async def replay():
                nonlocal pending
                if pending:
                    pending = False
                    return {
                        "type": "http.request",
                        "body": bytes(data),
                        "more_body": False,
                    }
                return await original_receive()

            receive = replay
        await self.app(scope, receive, secure_send)


class CredentialThrottle:
    """Bounded process-local failed-attempt rate limit, keyed by transport peer.

    A trusted reverse proxy must replace client-address headers. This is not a
    distributed rate limiter and does not substitute for a random owner token.
    """

    def __init__(self, *, limit=8, window=60.0, max_peers=256, clock=time.monotonic):
        self.limit = limit
        self.window = window
        self.max_peers = max_peers
        self._clock = clock
        self._lock = Lock()
        self._failures = {}

    @staticmethod
    def _peer(scope):
        try:
            return str(ipaddress.ip_address(scope["client"][0]))
        except (KeyError, IndexError, ValueError, TypeError):
            return "unknown"

    def _prune(self, now):
        for peer, (_, deadline) in list(self._failures.items()):
            if now >= deadline:
                del self._failures[peer]

    def check(self, scope):
        with self._lock:
            now = self._clock()
            self._prune(now)
            count, deadline = self._failures.get(self._peer(scope), (0, now))
            return max(1, ceil(deadline - now)) if count >= self.limit else 0

    def failed(self, scope):
        with self._lock:
            now = self._clock()
            self._prune(now)
            peer = self._peer(scope)
            if peer not in self._failures and len(self._failures) >= self.max_peers:
                self._failures.pop(next(iter(self._failures)))
            count, deadline = self._failures.get(peer, (0, now + self.window))
            self._failures[peer] = (count + 1, deadline)

    def succeeded(self, scope):
        with self._lock:
            self._failures.pop(self._peer(scope), None)
