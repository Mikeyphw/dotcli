from __future__ import annotations

"""Helpers for launching the dotcli web server."""

import os

from dotcli.errors import ValidationError

_LOCAL_BIND_HOSTS = {"127.0.0.1", "::1", "localhost"}


def _remote_binding_allowed() -> bool:
    return os.environ.get("DOTCLI_WEB_ALLOW_REMOTE", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def ensure_localhost_binding(host: str) -> None:
    normalized = str(host or "").strip().lower()
    if normalized in _LOCAL_BIND_HOSTS:
        return
    if _remote_binding_allowed():
        return
    raise ValidationError(
        "Web UI binds to localhost only by default. Use 127.0.0.1, ::1, or localhost, "
        "or set DOTCLI_WEB_ALLOW_REMOTE=1 when you explicitly want remote access."
    )


def run_web_server(
    *,
    host: str = "127.0.0.1",
    port: int = 8080,
    reload: bool = False,
) -> int:
    ensure_localhost_binding(host)
    try:
        import uvicorn
    except (
        ImportError
    ) as exc:  # pragma: no cover - exercised through CLI error handling
        raise ValidationError(
            "Web server dependencies are not installed. Install dotcli with the 'web' extra."
        ) from exc

    if reload:
        uvicorn.run(
            "dotcli.web.app:create_app",
            host=host,
            port=port,
            reload=True,
            factory=True,
        )
    else:
        from dotcli.web.app import create_app

        uvicorn.run(create_app(), host=host, port=port, reload=False)
    return 0


def main() -> int:
    return run_web_server()


if __name__ == "__main__":
    raise SystemExit(main())
