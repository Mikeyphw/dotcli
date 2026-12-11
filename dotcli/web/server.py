from __future__ import annotations

"""Helpers for launching the dotcli web server."""

import argparse
import sys

from dotcli.cli.runtime import handle_top_level_exception
from dotcli.errors import DotcliError, ValidationError, translate_legacy_error
from dotcli.runtime_context import RuntimeContext, current_runtime
from dotcli.version import get_version
from dotcli.web.auth import configured_token, remote_enabled
from dotcli.web.security import LOCAL_HOSTS, configured_hosts, trusted_proxy_ips

_LOCAL_BIND_HOSTS = {"127.0.0.1", "::1", "localhost"}


def ensure_localhost_binding(host: str) -> None:
    normalized = str(host or "").strip().lower()
    if normalized in _LOCAL_BIND_HOSTS:
        return
    if remote_enabled():
        if not configured_token():
            raise ValidationError(
                "Remote Web UI binding requires DOTCLI_WEB_AUTH_TOKEN in addition to "
                "DOTCLI_WEB_ALLOW_REMOTE=1 so mutation and remote-command surfaces are not exposed unauthenticated."
            )
        return
    raise ValidationError(
        "Web UI binds to localhost only by default. Use 127.0.0.1, ::1, or localhost, "
        "or set DOTCLI_WEB_ALLOW_REMOTE=1 when you explicitly want remote access."
    )


def create_runtime_app():
    from dotcli.web.app import create_app

    return create_app(runtime_context=RuntimeContext.capture())


def run_web_server(
    *,
    host: str = "127.0.0.1",
    port: int = 8080,
    reload: bool = False,
) -> int:
    ensure_localhost_binding(host)
    hosts = configured_hosts()
    proxies = trusted_proxy_ips()
    if host.strip().lower() not in LOCAL_HOSTS and not hosts.difference(LOCAL_HOSTS):
        raise ValidationError(
            "Remote Web binding requires explicit DOTCLI_WEB_ALLOWED_HOSTS."
        )
    options = {
        "proxy_headers": bool(proxies),
        "forwarded_allow_ips": proxies,
        "access_log": False,
    }
    try:
        import uvicorn
    except ImportError as exc:  # pragma: no cover - exercised through CLI boundary
        raise ValidationError(
            "Web server dependencies are not installed. "
            "Install dotcli with the 'web' extra."
        ) from exc

    if reload:
        if (
            current_runtime() is not None
            and current_runtime() != RuntimeContext.capture()
        ):
            raise ValidationError(
                "Reload requires the runtime context to match the process environment; use non-reload mode for an explicitly supplied context."
            )
        uvicorn.run(
            "dotcli.web.server:create_runtime_app",
            host=host,
            port=port,
            reload=True,
            factory=True,
            **options,
        )
    else:
        from dotcli.web.app import create_app

        uvicorn.run(
            create_app(runtime_context=current_runtime() or RuntimeContext.capture()),
            host=host,
            port=port,
            reload=False,
            **options,
        )
    return 0


def build_web_parser() -> argparse.ArgumentParser:
    """Build the compatibility parser used by the dotcli-web console script."""
    parser = argparse.ArgumentParser(
        prog="dotcli-web",
        description="Launch the local dotcli web UI",
    )
    parser.add_argument(
        "--host", default="127.0.0.1", help="Bind host for the local web server"
    )
    parser.add_argument(
        "--port", type=int, default=8080, help="Bind port for the local web server"
    )
    parser.add_argument(
        "--reload", action="store_true", help="Enable auto-reload for development"
    )
    parser.add_argument(
        "--version", action="version", version=f"dotcli-web {get_version()}"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_web_parser()
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    try:
        return run_web_server(host=args.host, port=args.port, reload=args.reload)
    except (KeyboardInterrupt, EOFError, DotcliError) as exc:
        return handle_top_level_exception(exc)
    except Exception as exc:
        translated = translate_legacy_error(exc)
        if translated is exc:
            raise
        return handle_top_level_exception(translated)


if __name__ == "__main__":
    raise SystemExit(main())
