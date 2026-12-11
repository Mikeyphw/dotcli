"""Request-boundary regressions; no production exception for a test host."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from dotcli.errors import ValidationError
from dotcli.web.app import CSRF_COOKIE_NAME, create_app
from dotcli.web.security import (
    MAX_REQUEST_BODY,
    WebSecurityMiddleware,
    configured_hosts,
    trusted_proxy_ips,
)

TOKEN = "m14-private-fixture-token"


@pytest.fixture(autouse=True)
def clean_web_config(monkeypatch):
    for key in (
        "DOTCLI_WEB_AUTH_TOKEN",
        "DOTCLI_WEB_ALLOW_REMOTE",
        "DOTCLI_WEB_ALLOWED_HOSTS",
        "DOTCLI_WEB_TRUSTED_PROXY_IPS",
    ):
        monkeypatch.delenv(key, raising=False)


def client(url="http://localhost", peer="127.0.0.1", **kwargs):
    return TestClient(create_app(), base_url=url, client=(peer, 50000), **kwargs)


@pytest.mark.parametrize(
    "host",
    [
        "attacker.example",
        "localhost.attacker.example",
        "localhost@attacker.example",
        "localhost:65536",
        "localhost:",
        "junk[::1]",
        "[::1]junk",
        "127.0.0.1%00",
        "127.0.0.1,evil",
        "localhost.",
    ],
)
def test_rebinding_and_malformed_host_refused(host):
    with client() as web:
        response = web.get("/openapi.json", headers={"Host": host})
        assert response.status_code == 400
        assert response.headers["cache-control"] == "no-store"
        assert host not in response.text


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "https://attacker.example"},
        {"Origin": "http://localhost:8080"},
        {"Origin": "null"},
        {"Origin": "http://localhost/"},
        {"Referer": "http://127.0.0.1/operations"},
        {"Sec-Fetch-Site": "cross-site"},
        {"Origin": "http://localhost", "Referer": "http://evil.example/"},
    ],
)
def test_cross_origin_denied_before_mutation(monkeypatch, headers):
    calls = []
    monkeypatch.setattr(
        "dotcli.execution_coordinator.request_execution_cancel",
        lambda *args: calls.append(args),
    )
    with client() as web:
        assert web.get("/openapi.json").status_code == 200
        csrf = web.cookies.get(CSRF_COOKIE_NAME)
        response = web.post(
            "/operations/execution/test/cancel",
            headers=headers,
            data={"csrf_token": csrf},
        )
        assert response.status_code == 403
        assert not calls


def test_same_origin_and_nonbrowser_forms_preserved(monkeypatch):
    calls = []
    monkeypatch.setattr(
        "dotcli.execution_coordinator.request_execution_cancel",
        lambda identifier: calls.append(identifier),
    )
    with client() as web:
        assert web.get("/openapi.json").status_code == 200
        csrf = web.cookies.get(CSRF_COOKIE_NAME)
        for headers in (
            {
                "Origin": "http://localhost:80",
                "Referer": "http://localhost/operations?x=1",
            },
            {},
        ):
            assert (
                web.post(
                    "/operations/execution/test/cancel",
                    headers=headers,
                    data={"csrf_token": csrf},
                    follow_redirects=False,
                ).status_code
                == 303
            )
        assert calls == ["test", "test"]


def test_remote_tls_and_explicit_host_required(monkeypatch):
    monkeypatch.setenv("DOTCLI_WEB_ALLOW_REMOTE", "1")
    monkeypatch.setenv("DOTCLI_WEB_AUTH_TOKEN", TOKEN)
    monkeypatch.setenv("DOTCLI_WEB_ALLOWED_HOSTS", "admin.example,2001:db8::10")
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with client("http://admin.example", "192.0.2.4") as web:
        assert (
            web.get(
                "/openapi.json", headers={**headers, "X-Forwarded-Proto": "https"}
            ).status_code
            == 403
        )
    with client("https://admin.example", "192.0.2.4") as web:
        assert web.get("/openapi.json", headers=headers).status_code == 200
        assert (
            web.get(
                "/openapi.json", headers={**headers, "Host": "unlisted.example"}
            ).status_code
            == 400
        )
    # Starlette TestClient splits bracketed IPv6 netlocs at the first colon;
    # exercise the actual ASGI request boundary with HTTPX's IPv6-safe transport.
    import httpx

    async def ipv6_request():
        transport = httpx.ASGITransport(app=create_app(), client=("192.0.2.4", 50000))
        async with httpx.AsyncClient(
            transport=transport, base_url="https://[2001:db8::10]"
        ) as web:
            return await web.get("/openapi.json", headers=headers)

    assert asyncio.run(ipv6_request()).status_code == 200
    # Spoofing a local Host or forwarding headers does not admit cleartext remote requests.
    with client("http://localhost", "192.0.2.4") as web:
        assert (
            web.get(
                "/openapi.json", headers={**headers, "X-Forwarded-For": "127.0.0.1"}
            ).status_code
            == 403
        )
    monkeypatch.delenv("DOTCLI_WEB_ALLOW_REMOTE")
    with client("https://admin.example", "192.0.2.4") as web:
        assert web.get("/openapi.json", headers=headers).status_code == 403


def test_proxy_policy_and_server_launch(monkeypatch):
    import sys
    from types import SimpleNamespace

    from dotcli.web.server import run_web_server

    calls = []
    monkeypatch.setitem(
        sys.modules, "uvicorn", SimpleNamespace(run=lambda *a, **kw: calls.append(kw))
    )
    run_web_server(reload=True)
    assert calls[-1]["proxy_headers"] is False
    assert calls[-1]["forwarded_allow_ips"] == ""
    assert calls[-1]["access_log"] is False
    monkeypatch.setenv("DOTCLI_WEB_TRUSTED_PROXY_IPS", "127.0.0.1,::1")
    assert trusted_proxy_ips() == "127.0.0.1,::1"
    run_web_server(reload=True)
    assert calls[-1]["proxy_headers"] is True
    assert calls[-1]["forwarded_allow_ips"] == "127.0.0.1,::1"
    for bad in ("*", "10.0.0.0/8", "proxy.example", "127.0.0.1,"):
        monkeypatch.setenv("DOTCLI_WEB_TRUSTED_PROXY_IPS", bad)
        with pytest.raises(ValidationError):
            trusted_proxy_ips()
    monkeypatch.delenv("DOTCLI_WEB_TRUSTED_PROXY_IPS")
    monkeypatch.setenv("DOTCLI_WEB_ALLOW_REMOTE", "1")
    monkeypatch.setenv("DOTCLI_WEB_AUTH_TOKEN", TOKEN)
    with pytest.raises(ValidationError, match="ALLOWED_HOSTS"):
        run_web_server(host="0.0.0.0", reload=True)
    for bad in ("*", "*.example", "admin.example:443", "admin.example,"):
        monkeypatch.setenv("DOTCLI_WEB_ALLOWED_HOSTS", bad)
        with pytest.raises(ValidationError):
            configured_hosts()
    monkeypatch.setenv("DOTCLI_WEB_ALLOWED_HOSTS", "admin.example")
    run_web_server(host="0.0.0.0", reload=True)
    assert calls[-1]["host"] == "0.0.0.0"


def test_body_limit_and_media_type_before_handler(monkeypatch):
    calls = []
    monkeypatch.setattr(
        "dotcli.execution_coordinator.request_execution_cancel",
        lambda identifier: calls.append(identifier),
    )
    with client() as web:
        web.get("/openapi.json")
        csrf = web.cookies.get(CSRF_COOKIE_NAME)
        route = "/operations/execution/test/cancel"
        assert (
            web.post(
                route, data={"csrf_token": csrf, "oversize": "a" * MAX_REQUEST_BODY}
            ).status_code
            == 413
        )
        assert (
            web.post(
                route,
                content=iter(
                    [b"a" * (MAX_REQUEST_BODY // 2), b"b" * (MAX_REQUEST_BODY // 2 + 1)]
                ),
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            ).status_code
            == 413
        )
        assert web.post(route, json={"csrf_token": csrf}).status_code == 415
        assert not calls


@pytest.mark.parametrize(
    "extra,status",
    [
        ([(b"host", b"localhost")], 400),
        ([(b"origin", b"http://localhost"), (b"origin", b"http://localhost")], 400),
        ([(b"authorization", b"Bearer x"), (b"authorization", b"Bearer y")], 400),
        ([(b"content-length", b"2"), (b"transfer-encoding", b"chunked")], 400),
        ([(b"content-length", b"999999999999999999999999999")], 400),
        ([(b"content-length", b"3")], 400),
    ],
)
def test_ambiguous_raw_asgi_headers(extra, status):
    sent = []

    async def downstream(*args):
        pytest.fail("invalid request reached downstream")

    async def receive():
        return {"type": "http.request", "body": b"ab", "more_body": False}

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "scheme": "http",
        "method": "POST",
        "client": ("127.0.0.1", 1234),
        "headers": [(b"host", b"localhost"), *extra],
    }
    asyncio.run(
        WebSecurityMiddleware(downstream, allowed_hosts=configured_hosts())(
            scope, receive, send
        )
    )
    assert sent[0]["status"] == status


def test_headers_cover_success_refusal_stream_and_errors(monkeypatch):
    from dotcli.web.operations_stream import stream_manager

    monkeypatch.setattr(stream_manager, "get_job", lambda job_id: object())
    monkeypatch.setattr(
        stream_manager, "event_stream", lambda job_id: iter(["data: ok\n\n"])
    )
    monkeypatch.setattr(
        "dotcli.web.state.load_hosts_state",
        lambda *a, **kw: (_ for _ in ()).throw(
            RuntimeError("private exception detail")
        ),
    )
    with client("https://localhost", raise_server_exceptions=False) as web:
        for path, status in (
            ("/openapi.json", 200),
            ("/docs", 200),
            ("/redoc", 200),
            ("/operations/jobs/example/events", 200),
            ("/not-found", 404),
            ("/hosts", 500),
        ):
            response = web.get(path)
            assert response.status_code == status
            assert response.headers["x-frame-options"] == "DENY"
            assert (
                "frame-ancestors 'none'" in response.headers["content-security-policy"]
            )
            assert response.headers["x-content-type-options"] == "nosniff"
            assert response.headers["cache-control"] == "no-store"
            assert response.headers["referrer-policy"] == "no-referrer"
            assert response.headers["strict-transport-security"] == "max-age=31536000"
            assert "private exception detail" not in response.text
            if path in {"/docs", "/redoc"}:
                assert "/openapi.json" in response.text
                assert "cdn.jsdelivr" not in response.text
        assert "strict-transport-security" not in client().get("/openapi.json").headers


def test_login_rejects_cross_site_even_with_valid_csrf(monkeypatch):
    monkeypatch.setenv("DOTCLI_WEB_AUTH_TOKEN", TOKEN)
    with client() as web:
        web.get("/auth/login")
        csrf = web.cookies.get(CSRF_COOKIE_NAME)
        response = web.post(
            "/auth/login",
            headers={"Sec-Fetch-Site": "cross-site"},
            data={"csrf_token": csrf, "token": TOKEN},
            follow_redirects=False,
        )
        assert response.status_code == 403
        assert not web.cookies.get("dotcli_web_session")


def test_slow_request_body_rejected_before_dispatch(monkeypatch):
    from dotcli.web import security

    monkeypatch.setattr(security, "REQUEST_BODY_TIMEOUT_SECONDS", 0.01)
    sent = []

    async def downstream(*args):
        pytest.fail("slow request reached downstream")

    async def receive():
        await asyncio.sleep(1)
        return {"type": "http.request", "body": b"a", "more_body": False}

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "scheme": "http",
        "method": "POST",
        "client": ("127.0.0.1", 1234),
        "headers": [(b"host", b"localhost")],
    }
    asyncio.run(
        WebSecurityMiddleware(downstream, allowed_hosts=configured_hosts())(
            scope, receive, send
        )
    )
    assert sent[0]["status"] == 408


def test_known_and_multiline_credentials_removed_from_errors_and_streams(monkeypatch):
    import base64

    from dotcli.web.errors import build_error_state
    from dotcli.web.operations_stream import redact_sensitive_text
    from dotcli.web.state import _redact_sensitive_text

    secret = "known-unlabelled-token-value"
    encoded = base64.b64encode(f"dotcli:{secret}".encode()).decode()
    monkeypatch.setenv("DOTCLI_WEB_AUTH_TOKEN", secret)
    monkeypatch.setenv("DOTCLI_SECRET_KEY", "test-passphrase")
    text = (
        f'failed {secret} {encoded} test-passphrase password="first line\nsecond line"'
    )
    for rendered in (
        redact_sensitive_text(text),
        _redact_sensitive_text(text),
        build_error_state(ValidationError(text), path="/operations").detail,
    ):
        assert all(
            value not in rendered
            for value in (
                secret,
                encoded,
                "test-passphrase",
                "first line",
                "second line",
            )
        )
        assert "[redacted]" in rendered


def test_failed_header_and_browser_attempts_share_bounded_throttle(monkeypatch):
    from dotcli.web.security import CredentialThrottle

    monkeypatch.setenv("DOTCLI_WEB_AUTH_TOKEN", TOKEN)
    now = [100.0]
    limiter = CredentialThrottle(limit=3, window=60.0, clock=lambda: now[0])
    monkeypatch.setattr("dotcli.web.app.CredentialThrottle", lambda: limiter)
    with client() as web:
        web.get("/auth/login")
        csrf = web.cookies.get(CSRF_COOKIE_NAME)
        assert (
            web.get(
                "/openapi.json", headers={"Authorization": "Bearer bad"}
            ).status_code
            == 401
        )
        assert (
            web.post(
                "/auth/login", data={"csrf_token": csrf, "token": "bad"}
            ).status_code
            == 401
        )
        assert (
            web.get("/openapi.json", headers={"X-Dotcli-Web-Token": "bad"}).status_code
            == 401
        )
        response = web.get(
            "/openapi.json", headers={"Authorization": f"Bearer {TOKEN}"}
        )
        assert response.status_code == 429
        assert int(response.headers["retry-after"]) >= 1
        now[0] += 60.0
        assert (
            web.get(
                "/openapi.json", headers={"Authorization": f"Bearer {TOKEN}"}
            ).status_code
            == 200
        )


def test_trusted_proxy_middleware_preserves_only_explicit_transport_identity(
    monkeypatch,
):
    import httpx
    from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

    monkeypatch.setenv("DOTCLI_WEB_AUTH_TOKEN", TOKEN)
    monkeypatch.setenv("DOTCLI_WEB_ALLOW_REMOTE", "1")
    monkeypatch.setenv("DOTCLI_WEB_ALLOWED_HOSTS", "admin.example")
    app = ProxyHeadersMiddleware(create_app(), trusted_hosts="127.0.0.1")
    headers = {
        "Authorization": f"Bearer {TOKEN}",
        "X-Forwarded-Proto": "https",
        "X-Forwarded-For": "192.0.2.20",
    }

    async def request(peer):
        transport = httpx.ASGITransport(app=app, client=(peer, 50000))
        async with httpx.AsyncClient(
            transport=transport, base_url="http://admin.example"
        ) as web:
            return await web.get("/openapi.json", headers=headers)

    assert asyncio.run(request("127.0.0.1")).status_code == 200
    assert asyncio.run(request("192.0.2.21")).status_code == 403
