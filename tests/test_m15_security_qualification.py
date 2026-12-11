"""Cumulative security qualification against actual application boundaries."""

import json
import socket
import threading
import time

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from dotcli import shell_assets
from dotcli.config_io import dump_yaml
from dotcli.web.app import CSRF_COOKIE_NAME, create_app
from dotcli.web.security import redact_web_text
from tests.test_shell_assets import _patch_paths

TOKEN = "fixture-owner-token-m15"
SECRET = 'fixture-secret-quote"-suffix\nsecond-line'


@pytest.fixture
def web(monkeypatch):
    monkeypatch.setenv("DOTCLI_WEB_AUTH_TOKEN", TOKEN)
    for key in (
        "DOTCLI_WEB_ALLOW_REMOTE",
        "DOTCLI_WEB_ALLOWED_HOSTS",
        "DOTCLI_WEB_TRUSTED_PROXY_IPS",
    ):
        monkeypatch.delenv(key, raising=False)
    return create_app()


def test_all_mutating_routes_require_authentication_and_csrf(web):
    from fastapi.routing import APIRoute

    routes = [
        r.path.replace("{identifier}", "missing").replace("{job_id}", "missing")
        for r in web.routes
        if isinstance(r, APIRoute) and "POST" in r.methods
    ]
    assert set(routes) == {
        "/auth/login",
        "/auth/logout",
        "/symlinks/preview",
        "/symlinks/apply",
        "/api/deployment/reconcile",
        "/api/git/continue",
        "/operations/run",
        "/operations/execution/missing/cancel",
        "/operations/jobs/missing/cancel",
        "/operations/jobs/missing/reconcile",
    }
    with TestClient(
        web, base_url="http://localhost", client=("127.0.0.1", 50000)
    ) as client:
        for path in routes:
            response = client.post(
                path,
                data={"csrf_token": "forged", "confirmed": "yes"},
                follow_redirects=False,
            )
            assert response.status_code == (400 if path == "/auth/login" else 401), path
        headers = {"Authorization": f"Bearer {TOKEN}"}
        client.get("/openapi.json", headers=headers)
        for path in routes:
            response = client.post(
                path,
                data={"csrf_token": "forged", "confirmed": "yes"},
                headers=headers,
                follow_redirects=False,
            )
            assert response.status_code == 400, path
            assert response.headers["cache-control"] == "no-store"
            response = client.post(
                path,
                data={
                    "csrf_token": client.cookies.get(CSRF_COOKIE_NAME),
                    "confirmed": "yes",
                },
                headers={**headers, "Origin": "https://foreign.invalid"},
                follow_redirects=False,
            )
            assert response.status_code == 403, path


def test_all_read_routes_refuse_anonymous_access(web):
    with TestClient(
        web, base_url="http://localhost", client=("127.0.0.1", 50000)
    ) as client:
        routes = [
            r.path
            for r in web.routes
            if "GET" in (getattr(r, "methods", None) or set())
        ]
        for path in routes:
            if path == "/auth/login":
                continue
            path = path.replace("{identifier}", "missing").replace(
                "{job_id}", "missing"
            )
            assert client.get(path).status_code == 401, path
        assert client.get("/static/app.js").status_code == 401


def test_legacy_metadata_and_migration_do_not_publish_secret(tmp_path, monkeypatch):
    _patch_paths(monkeypatch, tmp_path)
    monkeypatch.setenv(shell_assets.SECRET_KEY_ENV, "fixture-passphrase")
    data = {
        "env": {
            "API_TOKEN": {
                "name": "API_TOKEN",
                "scope": "common",
                "enabled": True,
                "value": SECRET,
                "description": SECRET,
                "tags": [SECRET, "fixture-secret-quote"],
            }
        }
    }
    dump_yaml(shell_assets.env_file(), data)
    before = json.dumps(shell_assets.env_rows("host1", "user"))
    assert "fixture-secret-quote" not in before
    assert shell_assets.secret_storage("contain")["converted"] == 1
    assert "fixture-secret-quote" not in shell_assets.env_file().read_text()
    assert shell_assets.load_env_secrets() == {"api_token": SECRET}
    assert "fixture-secret-quote" not in json.dumps(
        shell_assets.render_shell_assets("host1", "user")
    )
    generated = (
        shell_assets.generated_shell_assets_dir() / "host1/user/common-exports.sh"
    )
    assert generated.stat().st_mode & 0o777 == 0o600
    assert generated.parent.stat().st_mode & 0o777 == 0o700


@pytest.mark.parametrize("label", ["token", "password", "api_key", "client_secret"])
def test_structured_log_credentials_redacted(label):
    encoded = json.dumps({label: SECRET, "safe": "retained"})
    result = redact_web_text(encoded)
    assert "fixture-secret-quote" not in result
    assert "second-line" not in result
    assert "retained" in result


def test_live_loopback_http_boundary(web):
    # Real TCP listener on an ephemeral loopback port; never a public bind.
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(
            web,
            log_level="critical",
            access_log=False,
            proxy_headers=False,
            lifespan="off",
        )
    )
    worker = threading.Thread(
        target=server.run, kwargs={"sockets": [sock]}, daemon=True
    )
    worker.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started and worker.is_alive() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert server.started
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}", timeout=5, trust_env=False
        ) as client:
            assert client.get("/openapi.json").status_code == 401
            headers = {"Authorization": f"Bearer {TOKEN}"}
            assert client.get("/openapi.json", headers=headers).status_code == 200
            assert (
                client.get(
                    "/openapi.json", headers={**headers, "Host": "attacker.invalid"}
                ).status_code
                == 400
            )
            assert (
                client.post(
                    "/operations/run",
                    headers={**headers, "Origin": "http://foreign.invalid"},
                    data={"confirmed": "yes"},
                ).status_code
                == 403
            )
    finally:
        server.should_exit = True
        worker.join(10)
        sock.close()
        assert not worker.is_alive()
