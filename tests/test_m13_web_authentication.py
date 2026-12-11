"""Real HTTP boundary and session lifecycle regressions."""

import pytest
from fastapi.testclient import TestClient

from dotcli.web import auth
from dotcli.web.app import CSRF_COOKIE_NAME, create_app

TOKEN = "test-only-long-random-token-not-a-production-secret"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("DOTCLI_WEB_AUTH_TOKEN", TOKEN)
    monkeypatch.delenv("DOTCLI_WEB_ALLOW_REMOTE", raising=False)
    with TestClient(
        create_app(), base_url="https://localhost", client=("127.0.0.1", 50000)
    ) as client:
        yield client


def login(client, token=TOKEN):
    page = client.get("/auth/login", follow_redirects=False)
    assert page.status_code == 200
    csrf = client.cookies.get(CSRF_COOKIE_NAME)
    return client.post(
        "/auth/login", data={"token": token, "csrf_token": csrf}, follow_redirects=False
    )


def test_browser_session_and_logout(client):
    assert client.get("/openapi.json").status_code == 401
    response = login(client)
    assert response.status_code == 303 and response.headers["location"] == "/"
    cookies = response.headers.get_list("set-cookie")
    session_cookie = next(
        c for c in cookies if c.startswith(auth.SESSION_COOKIE_NAME + "=")
    )
    assert (
        "HttpOnly" in session_cookie
        and "Secure" in session_cookie
        and "SameSite=strict" in session_cookie
    )
    assert TOKEN not in response.text and TOKEN not in session_cookie
    saved = client.cookies.get(auth.SESSION_COOKIE_NAME)
    assert client.get("/openapi.json").status_code == 200
    assert client.get("/static/app.css").status_code == 200
    assert client.get("/openapi.json").headers["cache-control"] == "no-store"
    assert (
        client.post(
            "/auth/logout",
            data={"csrf_token": client.cookies.get(CSRF_COOKIE_NAME)},
            follow_redirects=False,
        ).status_code
        == 303
    )
    client.cookies.set(auth.SESSION_COOKIE_NAME, saved)
    assert client.get("/openapi.json").status_code == 401


@pytest.mark.parametrize(
    "path,method",
    [
        ("/", "GET"),
        ("/static/app.js", "GET"),
        ("/docs", "GET"),
        ("/operations/execution/unknown/receipt", "GET"),
        ("/operations/jobs/unknown/events", "GET"),
        ("/operations/run", "POST"),
        ("/auth/logout", "POST"),
        ("/auth/login", "PUT"),
    ],
)
def test_unauthenticated_routes_refuse(client, path, method):
    assert client.request(method, path).status_code == 401


def test_invalid_login_never_echoes_credential(client):
    response = login(client, "wrong-token-sentinel")
    assert response.status_code == 401
    assert "wrong-token-sentinel" not in response.text
    assert client.cookies.get(auth.SESSION_COOKIE_NAME) is None
    assert client.get("/openapi.json").status_code == 401


def test_login_requires_csrf_and_cookie(client):
    assert (
        client.post(
            "/auth/login", data={"token": TOKEN, "csrf_token": "forged"}
        ).status_code
        == 400
    )
    assert client.cookies.get(auth.SESSION_COOKIE_NAME) is None
    assert client.post("/auth/login", data={"token": TOKEN}).status_code == 400


def test_session_csrf_cannot_be_replaced_by_client_cookie(client):
    assert login(client).status_code == 303
    session = client.cookies.get(auth.SESSION_COOKIE_NAME)
    client.cookies.clear()
    client.cookies.set(auth.SESSION_COOKIE_NAME, session)
    client.cookies.set(CSRF_COOKIE_NAME, "attacker-supplied")
    assert (
        client.post(
            "/auth/logout",
            data={"csrf_token": "attacker-supplied"},
            follow_redirects=False,
        ).status_code
        == 400
    )
    assert client.get("/openapi.json").status_code == 200


def test_rotation_removal_and_restart_revoke(client, monkeypatch):
    assert login(client).status_code == 303
    old_session = client.cookies.get(auth.SESSION_COOKIE_NAME)
    monkeypatch.setenv("DOTCLI_WEB_AUTH_TOKEN", "new-token")
    assert client.get("/openapi.json").status_code == 401
    assert (
        client.get(
            "/openapi.json", headers={"Authorization": "Bearer new-token"}
        ).status_code
        == 200
    )
    monkeypatch.delenv("DOTCLI_WEB_AUTH_TOKEN")
    assert client.get("/openapi.json").status_code == 401
    monkeypatch.setenv("DOTCLI_WEB_AUTH_TOKEN", TOKEN)
    assert client.get("/openapi.json").status_code == 401
    with TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    ) as other:
        other.cookies.set(auth.SESSION_COOKIE_NAME, old_session)
        assert other.get("/openapi.json").status_code == 401


def test_header_auth_preserved_and_invalid_header_no_cookie_fallback(client):
    assert client.get("/openapi.json", auth=("dotcli", TOKEN)).status_code == 200
    assert (
        client.get(
            "/openapi.json", headers={"Authorization": f"Bearer {TOKEN}"}
        ).status_code
        == 200
    )
    assert (
        client.get("/openapi.json", headers={"X-Dotcli-Web-Token": TOKEN}).status_code
        == 200
    )
    assert login(client).status_code == 303
    for header in (
        "Basic invalid!",
        "Bearer wrong",
        "Unknown whatever",
        "Basic",
        "Basic d3Jvbmc6d3Jvbmc=",
    ):
        assert (
            client.get("/openapi.json", headers={"Authorization": header}).status_code
            == 401
        )


def test_expiration_capacity_and_no_raw_session_id(monkeypatch):
    monkeypatch.setenv("DOTCLI_WEB_AUTH_TOKEN", TOKEN)
    now = [100.0]
    monkeypatch.setattr(auth.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(auth, "MAX_SESSIONS", 2)
    store = auth.WebAuth()
    first, _ = store.login(TOKEN)
    second, _ = store.login(TOKEN)
    third, _ = store.login(TOKEN)
    assert store.authenticate("", "", first) == (False, None)
    assert store.authenticate("", "", second)[0]
    assert store.authenticate("", "", third)[0]
    assert len(store._sessions) == 2 and all(
        isinstance(key, bytes) for key in store._sessions
    )
    now[0] += auth.SESSION_TTL_SECONDS
    assert store.authenticate("", "", third) == (False, None)
    assert not store._sessions


def test_session_rechecks_auth_during_stream(client, monkeypatch):
    from dotcli.web.operations_stream import stream_manager

    assert login(client).status_code == 303
    monkeypatch.setattr(stream_manager, "get_job", lambda job_id: object())

    def events(job_id):
        yield "data: allowed\n\n"
        monkeypatch.setenv("DOTCLI_WEB_AUTH_TOKEN", "rotated")
        yield "data: must-not-leak\n\n"

    monkeypatch.setattr(stream_manager, "event_stream", events)
    response = client.get("/operations/jobs/test/events")
    assert response.status_code == 200
    assert "allowed" in response.text and "must-not-leak" not in response.text


def test_default_local_without_token_and_remote_missing_token(monkeypatch):
    monkeypatch.delenv("DOTCLI_WEB_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("DOTCLI_WEB_ALLOW_REMOTE", raising=False)
    with TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    ) as local:
        assert local.get("/openapi.json").status_code == 200
    monkeypatch.setenv("DOTCLI_WEB_ALLOW_REMOTE", "1")
    with TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    ) as remote:
        assert remote.get("/openapi.json").status_code == 401
        assert login(remote).status_code == 401
