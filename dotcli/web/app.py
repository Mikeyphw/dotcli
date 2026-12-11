"""FastAPI application factory for the dotcli web UI."""

from __future__ import annotations

import logging
import secrets
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Optional
from urllib.parse import urlencode

from dotcli.runtime_context import RuntimeContext, current_runtime, runtime_scope
from dotcli.version import get_version
from dotcli.web.auth import SESSION_COOKIE_NAME, SESSION_TTL_SECONDS, WebAuth
from dotcli.web.security import (
    CredentialThrottle,
    WebSecurityMiddleware,
    configured_hosts,
    security_headers,
)

try:  # pragma: no cover - exercised through create_app() when web deps are installed
    from fastapi import Request as FastAPIRequest
except ImportError:  # pragma: no cover - keeps module import-safe without web deps

    class FastAPIRequest:  # type: ignore[no-redef]
        pass


# FastAPI evaluates route annotations at runtime; retain Python 3.9 compatibility.
NullableText = Optional[str]

CSRF_COOKIE_NAME = "dotcli_csrf_token"


def create_app(*, runtime_context: RuntimeContext | None = None):
    bound_context = runtime_context or current_runtime()
    try:
        from fastapi import FastAPI, HTTPException
        from fastapi.responses import (
            HTMLResponse,
            JSONResponse,
            PlainTextResponse,
            RedirectResponse,
            StreamingResponse,
        )
        from fastapi.staticfiles import StaticFiles
        from fastapi.templating import Jinja2Templates
    except (
        ImportError
    ) as exc:  # pragma: no cover - exercised through CLI error handling
        from dotcli.errors import ValidationError

        raise ValidationError(
            "Web UI dependencies are not installed. Install dotcli with the 'web' extra."
        ) from exc

    from dotcli.errors import DotcliError, ValidationError
    from dotcli.execution_coordinator import (
        coordinated_execution,
        execution_history,
        execution_receipt,
        inspection_scope,
        request_execution_cancel,
    )
    from dotcli.web.errors import build_error_state
    from dotcli.web.operations_stream import (
        OperationStreamManager,
        format_duration,
        start_streamed_operation,
        stream_manager,
    )
    from dotcli.web.state import (
        apply_symlinks_state,
        load_binaries_state,
        load_completions_state,
        load_dashboard_state,
        load_diagnostics_state,
        load_hosts_state,
        load_operations_state,
        load_shell_assets_state,
        load_symlinks_state,
        load_tools_state,
        load_zsh_state,
        preview_symlinks_state,
        run_operation_action,
        validate_operation_request,
    )
    from dotcli.web.ui_models import BannerStat, PageBanner

    package_dir = Path(__file__).resolve().parent
    templates = Jinja2Templates(directory=str(package_dir / "templates"))

    app = FastAPI(
        title="dotcli web", version=get_version(), docs_url=None, redoc_url=None
    )
    if bound_context is not None:
        with runtime_scope(bound_context):
            stream_manager = OperationStreamManager(runtime=bound_context)
    allowed_hosts = configured_hosts()
    auth = WebAuth()
    credential_throttle = CredentialThrottle()

    if bound_context is not None:

        class RuntimeMiddleware:
            def __init__(self, app):
                self.app = app

            async def __call__(self, scope, receive, send):
                with runtime_scope(bound_context):
                    await self.app(scope, receive, send)

        app.add_middleware(RuntimeMiddleware)

    @app.middleware("http")
    async def read_only_discovery(request: FastAPIRequest, call_next):
        if request.method in {"GET", "HEAD"} or request.url.path == "/symlinks/preview":
            with inspection_scope():
                return await call_next(request)
        return await call_next(request)

    app.mount(
        "/static", StaticFiles(directory=str(package_dir / "static")), name="static"
    )

    nav_items = [
        {"label": "Dashboard", "href": "/"},
        {"label": "Hosts", "href": "/hosts"},
        {"label": "Symlinks", "href": "/symlinks"},
        {"label": "Zsh", "href": "/zsh"},
        {"label": "Shell Assets", "href": "/shell-assets"},
        {"label": "Binaries", "href": "/binaries"},
        {"label": "Completions", "href": "/completions"},
        {"label": "Tools", "href": "/tools"},
        {"label": "Operations", "href": "/operations"},
        {"label": "Diagnostics", "href": "/diagnostics"},
    ]

    _flash_states: dict[str, dict[str, object]] = {}
    _FLASH_TTL_SECONDS = 600.0
    _MAX_FLASH_STATES = 128
    _flash_lock = threading.Lock()

    def _navigation_query_suffix(request: FastAPIRequest) -> str:
        params: dict[str, str] = {}
        for key in ("host", "context"):
            value = str(request.query_params.get(key) or "").strip()
            if value:
                params[key] = value
        return f"?{urlencode(params)}" if params else ""

    def _prune_flash_states() -> None:
        now = time.monotonic()
        expired = [
            token
            for token, payload in _flash_states.items()
            if float(payload.get("expires_at", 0.0)) <= now
        ]
        for token in expired:
            _flash_states.pop(token, None)

    def _store_flash(kind: str, **payload: object) -> str:
        with _flash_lock:
            _prune_flash_states()
            if len(_flash_states) >= _MAX_FLASH_STATES:
                _flash_states.pop(next(iter(_flash_states)))
            token = secrets.token_urlsafe(18)
            _flash_states[token] = {
                "kind": kind,
                "expires_at": time.monotonic() + _FLASH_TTL_SECONDS,
                **payload,
            }
            return token

    def _load_flash(token: NullableText, kind: str) -> dict[str, object] | None:
        rendered = str(token or "").strip()
        if not rendered:
            return None
        with _flash_lock:
            _prune_flash_states()
            payload = _flash_states.get(rendered)
            if not payload or payload.get("kind") != kind:
                return None
            return payload

    def _redirect(path: str, **params: object) -> RedirectResponse:
        query = {
            key: str(value)
            for key, value in params.items()
            if value is not None and str(value) != ""
        }
        target = f"{path}?{urlencode(query)}" if query else path
        return RedirectResponse(target, status_code=303)

    def _csrf_token_for(request: FastAPIRequest) -> str:
        token = getattr(request.state, "csrf_token", None)
        if token:
            return token
        token = secrets.token_urlsafe(24)
        request.state.csrf_token = token
        return token

    @app.middleware("http")
    async def attach_csrf_cookie(request: FastAPIRequest, call_next):
        session = getattr(request.state, "web_session", None)
        request.state.csrf_token = (
            session.csrf if session else request.cookies.get(CSRF_COOKIE_NAME)
        ) or secrets.token_urlsafe(24)
        response = await call_next(request)
        if request.cookies.get(CSRF_COOKIE_NAME) != request.state.csrf_token:
            response.set_cookie(
                CSRF_COOKIE_NAME,
                request.state.csrf_token,
                httponly=False,
                secure=request.url.scheme == "https",
                samesite="lax",
            )
        return response

    def render(
        request: FastAPIRequest, template_name: str, status_code: int = 200, **context
    ):
        page_context = {
            "request": request,
            "nav_items": nav_items,
            "nav_query_suffix": _navigation_query_suffix(request),
            "csrf_token": _csrf_token_for(request),
            "web_session": getattr(request.state, "web_session", None) is not None,
            **context,
        }
        return templates.TemplateResponse(
            request=request,
            name=template_name,
            context=page_context,
            status_code=status_code,
        )

    def _is_truthy(value: object) -> bool:
        return str(value or "").lower() in {"1", "true", "on", "yes"}

    def _credentials(request: FastAPIRequest):
        return (
            request.headers.get("authorization", ""),
            request.headers.get("x-dotcli-web-token", ""),
            request.cookies.get(SESSION_COOKIE_NAME, ""),
        )

    def _throttled_response(retry_after: int):
        return PlainTextResponse(
            "Too many failed authentication attempts",
            status_code=429,
            headers={"Retry-After": str(retry_after)},
        )

    @app.middleware("http")
    async def require_web_auth(request: FastAPIRequest, call_next):
        credentials = _credentials(request)
        explicit = bool(credentials[0] or credentials[1]) and auth.required()
        if explicit:
            retry_after = credential_throttle.check(request.scope)
            if retry_after:
                return _throttled_response(retry_after)
        authenticated, session = auth.authenticate(*credentials)
        if explicit:
            if authenticated:
                credential_throttle.succeeded(request.scope)
            else:
                credential_throttle.failed(request.scope)
        request.state.web_session = session
        login_route = request.url.path == "/auth/login" and request.method in {
            "GET",
            "POST",
        }
        if not authenticated and not login_route:
            return PlainTextResponse(
                "DotCLI authentication required. Browser login: /auth/login",
                status_code=401,
                headers={
                    "WWW-Authenticate": 'Basic realm="DotCLI"',
                    "Cache-Control": "no-store",
                },
            )
        response = await call_next(request)
        if auth.required() or login_route:
            response.headers["Cache-Control"] = "no-store"
        return response

    async def _validate_csrf(request: FastAPIRequest) -> None:
        form = await request.form()
        submitted = str(form.get("csrf_token") or "").strip()
        cookie = request.cookies.get(CSRF_COOKIE_NAME, "")
        expected = getattr(request.state, "csrf_token", "")
        if (
            not submitted
            or not cookie
            or not expected
            or not secrets.compare_digest(submitted.encode(), expected.encode())
            or not secrets.compare_digest(cookie.encode(), expected.encode())
        ):
            raise ValidationError(
                "CSRF token validation failed. Reload the page and submit the form again."
            )

    def _login_page(request: FastAPIRequest, *, failed=False, status_code=200):
        return render(request, "login.html", status_code=status_code, failed=failed)

    @app.get("/auth/login", response_class=HTMLResponse)
    def web_login_page(request: FastAPIRequest):
        if not auth.required() or request.state.web_session:
            return _redirect("/")
        return _login_page(request)

    @app.post("/auth/login", response_class=HTMLResponse)
    async def web_login(request: FastAPIRequest):
        await _validate_csrf(request)
        form = await request.form()
        retry_after = credential_throttle.check(request.scope)
        if retry_after:
            return _throttled_response(retry_after)
        result = auth.login(
            str(form.get("token") or ""), request.cookies.get(SESSION_COOKIE_NAME, "")
        )
        if result is None:
            credential_throttle.failed(request.scope)
            return _login_page(request, failed=True, status_code=401)
        credential_throttle.succeeded(request.scope)
        identifier, session = result
        request.state.csrf_token = session.csrf
        response = _redirect("/")
        response.set_cookie(
            SESSION_COOKIE_NAME,
            identifier,
            max_age=SESSION_TTL_SECONDS,
            httponly=True,
            secure=request.url.scheme == "https",
            samesite="strict",
        )
        return response

    @app.post("/auth/logout")
    async def web_logout(request: FastAPIRequest):
        await _validate_csrf(request)
        auth.revoke(request.cookies.get(SESSION_COOKIE_NAME, ""))
        request.state.csrf_token = secrets.token_urlsafe(24)
        response = _redirect("/auth/login")
        response.delete_cookie(
            SESSION_COOKIE_NAME,
            httponly=True,
            secure=request.url.scheme == "https",
            samesite="strict",
        )
        return response

    @app.exception_handler(DotcliError)
    async def handle_dotcli_error(request: FastAPIRequest, exc: DotcliError):
        error_state = build_error_state(exc, path=str(request.url.path))
        return render(
            request,
            "error_page.html",
            page_title=error_state.title,
            page_subtitle="Request failed",
            active_path=str(request.url.path),
            error_state=error_state,
            status_code=error_state.status_code,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: FastAPIRequest, exc: Exception):
        # Do not expose arbitrary exception strings or request-derived credentials.
        error_state = build_error_state(
            exc, path=str(request.url.path), detail="Unexpected internal failure."
        )
        response = render(
            request,
            "error_page.html",
            page_title=error_state.title,
            page_subtitle="Unexpected failure",
            active_path=str(request.url.path),
            error_state=error_state,
            status_code=error_state.status_code,
        )

        response.headers.update(security_headers(request.url.scheme))
        return response

    @app.get("/docs", response_class=HTMLResponse, include_in_schema=False)
    @app.get("/redoc", response_class=HTMLResponse, include_in_schema=False)
    def local_api_reference(request: FastAPIRequest):
        return render(
            request,
            "api_reference.html",
            page_title="API reference",
            page_subtitle="Local endpoint documentation",
            paths=app.openapi().get("paths", {}),
        )

    def _render_symlinks_page(request: FastAPIRequest, state, *, error_state=None):
        return render(
            request,
            "symlinks.html",
            page_title="Symlinks",
            page_subtitle=f"Current host: {state.current_host}",
            state=state,
            active_path="/symlinks",
            error_state=error_state,
            page_feedback=_symlinks_feedback(state),
            status_code=error_state.status_code if error_state is not None else 200,
        )

    def _render_operations_page(
        request: FastAPIRequest,
        state,
        *,
        error_state=None,
        stream_job=None,
        selected_job_id=None,
    ):
        if getattr(state, "recent_jobs", None) is None:
            try:
                diagnostics = list(state.diagnostics or [])
                diagnostics.extend(getattr(stream_manager, "history_diagnostics", []))
                state = replace(
                    state,
                    diagnostics=diagnostics,
                    recent_jobs=stream_manager.recent_jobs(limit=10),
                )
            except (AttributeError, TypeError, ValueError):
                # Optional history must not obscure the original error page.
                logging.getLogger(__name__).warning(
                    "Operation history unavailable for page state"
                )
        try:
            shared_history = execution_history(limit=20)
            shared_history_error = False
        except (DotcliError, OSError, ValueError, TypeError):
            shared_history = []
            shared_history_error = True
        return render(
            request,
            "operations.html",
            page_title="Operations",
            page_subtitle=f"Current host: {state.current_host}",
            state=state,
            active_path="/operations",
            error_state=error_state,
            page_feedback=_operations_feedback(state),
            stream_job=stream_job,
            selected_job_id=selected_job_id,
            shared_history=shared_history,
            shared_history_error=shared_history_error,
            status_code=error_state.status_code if error_state is not None else 200,
        )

    def _banner(level: str, title: str, message: str, *, details=None, stats=None):
        return PageBanner(
            level=level,
            title=title,
            message=message,
            details=[str(item) for item in (details or []) if str(item).strip()],
            stats=[
                BannerStat(str(label), str(value)) for label, value in (stats or [])
            ],
        )

    def _dashboard_feedback(state):
        runtime = state.runtime
        diagnostics = state.diagnostics_state
        return _banner(
            "info",
            "Runtime overview",
            f"dotcli is running for {runtime.label}.",
            details=diagnostics.messages[:3],
            stats=[
                ("Cards", len(state.cards)),
                ("Known hosts", len(state.known_hosts)),
                ("Diagnostics", diagnostics.actionable_count),
            ],
        )

    def _hosts_feedback(state):
        query = getattr(state, "query", None)
        total = getattr(query, "total_count", None) or len(state.rows)
        sort = getattr(query, "sort", getattr(state, "sort", "host"))
        search = getattr(query, "search", getattr(state, "search", ""))
        runtime = getattr(state, "runtime", None)
        current_host = getattr(runtime, "label", getattr(state, "current_host", ""))
        detail_parts = [f"Sort: {sort}"]
        if search:
            detail_parts.insert(0, f"Search: {search}")
        return _banner(
            "info",
            "Host inventory",
            f"Showing {len(state.rows)} of {total} registered hosts.",
            details=detail_parts,
            stats=[
                ("Current host", current_host),
                ("Visible rows", len(state.rows)),
                ("Total hosts", total),
            ],
        )

    def _diagnostics_feedback(state):
        diagnostics = state.diagnostics_state
        if getattr(state, "warning_state", None):
            warning = state.warning_state
            return _banner(
                "warning",
                warning.title,
                warning.summary,
                details=warning.remediation[:3],
                stats=[
                    ("Messages", diagnostics.count),
                    ("Current host", state.runtime.current_host),
                ],
            )
        return _banner(
            "success",
            "Diagnostics loaded",
            "Shared service diagnostics completed without actionable warnings.",
            details=diagnostics.messages[:3],
            stats=[
                ("Messages", diagnostics.count),
                ("Context", state.runtime.context or "default"),
            ],
        )

    def _symlinks_feedback(state):
        if state.apply_summary:
            summary = state.apply_summary
            level = "warning" if summary.errors else "success"
            return _banner(
                level,
                "Apply result",
                f"{summary.created} link(s) created, {summary.skipped} skipped, {summary.errors} errors.",
                details=summary.error_messages[:3],
                stats=[
                    ("Selected hosts", len(state.selected_hosts)),
                    ("Planned links", state.total_links),
                    ("Backups", summary.backups),
                ],
            )
        level = "warning" if state.error else "info"
        return _banner(
            level,
            "Symlink plan",
            state.summary,
            details=state.selected_hosts[:3],
            stats=[
                ("Selected hosts", len(state.selected_hosts)),
                ("Planned links", state.total_links),
                ("Available hosts", len(state.available_hosts)),
            ],
        )

    def _zsh_feedback(state):
        diagnostics = state.diagnostics_state
        level = "warning" if diagnostics.has_actionable_messages else "info"
        return _banner(
            level,
            "Shell startup plan",
            f"Rendered {len(state.rendered_files)} file(s) for {state.runtime.label}.",
            details=diagnostics.messages[:3],
            stats=[
                ("Rendered files", len(state.rendered_files)),
                ("Source rows", len(state.source_rows)),
                ("Tools", len(state.tools)),
            ],
        )

    def _shell_assets_feedback(state):
        diagnostics = state.diagnostics_state
        inventory = state.inventory_state
        level = "warning" if diagnostics.has_actionable_messages else "info"
        return _banner(
            level,
            "Shell asset families",
            f"Loaded {len(state.families)} shell asset famil{'ies' if len(state.families) != 1 else 'y'}.",
            details=(diagnostics.messages + inventory.items)[:3],
            stats=[
                ("Families", len(state.families)),
                ("Diagnostics", diagnostics.count),
                ("Context", state.runtime.context or "default"),
            ],
        )

    def _binaries_feedback(state):
        query = state.query
        diagnostics = state.diagnostics_state
        inventory = state.inventory_state
        total = query.total_count or len(state.rows)
        level = "warning" if diagnostics.has_actionable_messages else "info"
        details = diagnostics.messages[:2] + inventory.items[:2]
        return _banner(
            level,
            "Binary inventory",
            f"Showing {len(state.rows)} of {total} binary rows.",
            details=details,
            stats=[
                ("Visible rows", len(state.rows)),
                ("Inventory findings", inventory.count),
                ("Diagnostics", diagnostics.count),
            ],
        )

    def _completions_feedback(state):
        query = state.query
        diagnostics = state.diagnostics_state
        inventory = state.inventory_state
        total = query.total_count or len(state.rows)
        level = "warning" if diagnostics.has_actionable_messages else "info"
        details = diagnostics.messages[:2] + inventory.items[:2]
        return _banner(
            level,
            "Completion inventory",
            f"Showing {len(state.rows)} of {total} completion rows.",
            details=details,
            stats=[
                ("Visible rows", len(state.rows)),
                ("Inventory findings", inventory.count),
                ("Diagnostics", diagnostics.count),
            ],
        )

    def _tools_feedback(state):
        query = state.query
        diagnostics = state.diagnostics_state
        total = query.total_count or len(state.rows)
        level = "warning" if diagnostics.has_actionable_messages else "info"
        return _banner(
            level,
            "Managed tools",
            f"Showing {len(state.rows)} of {total} tool rows for {state.runtime.label}.",
            details=diagnostics.messages[:3],
            stats=[
                ("Visible rows", len(state.rows)),
                ("Total rows", total),
                ("Diagnostics", diagnostics.count),
            ],
        )

    def _operations_feedback(state):
        if state.action_result:
            result = state.action_result
            return _banner(
                "warning" if result.failure_count else "success",
                "Operation result",
                result.summary,
                details=[entry.output for entry in result.entries[:3]],
                stats=[
                    ("Action", result.action),
                    ("Scope", result.scope),
                    ("Targets", result.target_count),
                ],
            )
        diagnostics = state.diagnostics_state
        return _banner(
            "info",
            "Operation controls",
            "Choose git or rsync actions and start with dry-run enabled.",
            details=diagnostics.messages[:3],
            stats=[
                ("Hosts", len(state.hosts)),
                ("Git", "ready" if state.git_available else "unavailable"),
                ("Rsync", "ready" if state.rsync_available else "unavailable"),
            ],
        )

    def _job_feedback(snapshot):
        lines = snapshot.get("lines", [])
        targets = snapshot.get("selected_hosts", [])
        return _banner(
            (
                "warning"
                if snapshot.get("status") not in {"success", "completed"}
                else "success"
            ),
            "Persisted job details",
            snapshot.get("summary") or "Operation job history entry.",
            details=[str(line) for line in lines[:3]],
            stats=[
                ("Status", snapshot.get("status", "unknown")),
                ("Targets", len(targets)),
                ("Duration", format_duration(snapshot.get("duration_seconds"))),
            ],
        )

    @app.get("/", response_class=HTMLResponse)
    def dashboard(
        request: FastAPIRequest, host: NullableText = None, context: NullableText = None
    ):
        state = load_dashboard_state(host=host, context=context)
        return render(
            request,
            "dashboard.html",
            page_title="Dashboard",
            page_subtitle=f"{state.current_host}:{state.context}",
            state=state,
            page_feedback=_dashboard_feedback(state),
            active_path="/",
        )

    @app.get("/hosts", response_class=HTMLResponse)
    def hosts(
        request: FastAPIRequest,
        host: NullableText = None,
        search: NullableText = None,
        sort: str = "host",
        page: int = 1,
        page_size: int = 25,
    ):
        state = load_hosts_state(
            host=host, search=search, sort=sort, page=page, page_size=page_size
        )
        return render(
            request,
            "hosts.html",
            page_title="Hosts",
            page_subtitle=f"Current host: {state.current_host}",
            state=state,
            page_feedback=_hosts_feedback(state),
            active_path="/hosts",
        )

    @app.get("/symlinks", response_class=HTMLResponse)
    def symlinks(
        request: FastAPIRequest,
        host: NullableText = None,
        all_hosts: bool = False,
        flash: NullableText = None,
    ):
        flashed = _load_flash(flash, "symlinks")
        if flashed and "state" in flashed:
            return _render_symlinks_page(
                request,
                flashed["state"],
                error_state=flashed.get("error_state"),
            )
        state = load_symlinks_state(host=host, all_hosts=all_hosts)
        error_state = (
            build_error_state(
                RuntimeError(state.error), path="/symlinks", detail=state.error
            )
            if state.error
            else None
        )
        return _render_symlinks_page(request, state, error_state=error_state)

    @app.post("/symlinks/preview", response_class=HTMLResponse)
    async def symlinks_preview(request: FastAPIRequest):
        await _validate_csrf(request)
        form = await request.form()
        host = str(form.get("host") or "") or None
        all_hosts = _is_truthy(form.get("all_hosts"))
        state = preview_symlinks_state(host=host, all_hosts=all_hosts)
        error_state = (
            build_error_state(
                RuntimeError(state.error), path="/symlinks/preview", detail=state.error
            )
            if state.error
            else None
        )
        flash = _store_flash("symlinks", state=state, error_state=error_state)
        return _redirect(
            "/symlinks",
            flash=flash,
            host=host,
            all_hosts="1" if all_hosts else None,
        )

    @app.post("/symlinks/apply", response_class=HTMLResponse)
    async def symlinks_apply(request: FastAPIRequest):
        await _validate_csrf(request)
        form = await request.form()
        host = str(form.get("host") or "") or None
        all_hosts = _is_truthy(form.get("all_hosts"))
        force = _is_truthy(form.get("force"))
        confirm_apply = _is_truthy(form.get("confirm_apply"))
        preview_id = str(form.get("preview_id") or "").strip() or None
        plan_digest = str(form.get("plan_digest") or "").strip() or None

        if not confirm_apply:
            with inspection_scope():
                state = load_symlinks_state(host=host, all_hosts=all_hosts)
            error_state = build_error_state(
                ValidationError(
                    "Live symlink apply requires confirmation. Tick the confirmation checkbox before applying changes."
                ),
                path="/symlinks/apply",
            )
            return _render_symlinks_page(request, state, error_state=error_state)

        try:
            with coordinated_execution(
                "web", "symlinks-apply", contract_action="symlinks-apply"
            ) as lease:
                state = apply_symlinks_state(
                    host=host,
                    all_hosts=all_hosts,
                    force=force,
                    preview_id=preview_id,
                    plan_digest=plan_digest,
                    require_preview=True,
                )
                if state.error:
                    lease.outcome = "error"
                    lease.exit_code = 5
            error_state = (
                build_error_state(
                    RuntimeError(state.error),
                    path="/symlinks/apply",
                    detail=state.error,
                )
                if state.error
                else None
            )
        except ValidationError as exc:
            with inspection_scope():
                state = load_symlinks_state(host=host, all_hosts=all_hosts)
            error_state = build_error_state(exc, path="/symlinks/apply")
            return _render_symlinks_page(request, state, error_state=error_state)

        flash = _store_flash("symlinks", state=state, error_state=error_state)
        return _redirect(
            "/symlinks",
            flash=flash,
            host=host,
            all_hosts="1" if all_hosts else None,
        )

    @app.get("/zsh", response_class=HTMLResponse)
    def zsh_page(
        request: FastAPIRequest, host: NullableText = None, context: NullableText = None
    ):
        state = load_zsh_state(host=host, context=context)
        error_state = (
            build_error_state(
                RuntimeError(state.error), path="/zsh", detail=state.error
            )
            if state.error
            else None
        )
        return render(
            request,
            "zsh.html",
            page_title="Zsh",
            page_subtitle=f"{state.current_host}:{state.context}",
            state=state,
            page_feedback=_zsh_feedback(state) if not state.error else None,
            active_path="/zsh",
            error_state=error_state,
            status_code=error_state.status_code if error_state is not None else 200,
        )

    @app.get("/shell-assets", response_class=HTMLResponse)
    def shell_assets_page(
        request: FastAPIRequest, host: NullableText = None, context: NullableText = None
    ):
        state = load_shell_assets_state(host=host, context=context)
        return render(
            request,
            "shell_assets.html",
            page_title="Shell Assets",
            page_subtitle=f"{state.current_host}:{state.context}",
            state=state,
            page_feedback=_shell_assets_feedback(state),
            active_path="/shell-assets",
        )

    @app.get("/binaries", response_class=HTMLResponse)
    def binaries_page(
        request: FastAPIRequest,
        search: NullableText = None,
        sort: str = "name",
        page: int = 1,
        page_size: int = 25,
    ):
        state = load_binaries_state(
            search=search, sort=sort, page=page, page_size=page_size
        )
        return render(
            request,
            "binaries.html",
            page_title="Binaries",
            page_subtitle="Managed executable assets",
            state=state,
            page_feedback=_binaries_feedback(state),
            active_path="/binaries",
        )

    @app.get("/completions", response_class=HTMLResponse)
    def completions_page(
        request: FastAPIRequest,
        search: NullableText = None,
        sort: str = "name",
        page: int = 1,
        page_size: int = 25,
    ):
        state = load_completions_state(
            search=search, sort=sort, page=page, page_size=page_size
        )
        return render(
            request,
            "completions.html",
            page_title="Completions",
            page_subtitle="Managed completion assets",
            state=state,
            page_feedback=_completions_feedback(state),
            active_path="/completions",
        )

    @app.get("/tools", response_class=HTMLResponse)
    def tools_page(
        request: FastAPIRequest,
        host: NullableText = None,
        context: NullableText = None,
        search: NullableText = None,
        sort: str = "name",
        page: int = 1,
        page_size: int = 25,
    ):
        state = load_tools_state(
            host=host,
            context=context,
            search=search,
            sort=sort,
            page=page,
            page_size=page_size,
        )
        return render(
            request,
            "tools.html",
            page_title="Tools",
            page_subtitle=f"{state.current_host}:{state.context}",
            state=state,
            page_feedback=_tools_feedback(state),
            active_path="/tools",
        )

    @app.get("/operations", response_class=HTMLResponse)
    def operations_page(
        request: FastAPIRequest,
        host: NullableText = None,
        job_id: NullableText = None,
        flash: NullableText = None,
    ):
        flashed = _load_flash(flash, "operations")
        if flashed and "state" in flashed:
            state = flashed["state"]
            stream_job = flashed.get("stream_job")
            selected_job_id = (
                str(flashed.get("selected_job_id") or job_id or "") or None
            )
            return _render_operations_page(
                request,
                state,
                error_state=getattr(state, "error_state", None),
                stream_job=stream_job,
                selected_job_id=selected_job_id,
            )

        state = load_operations_state(host=host)
        stream_job = stream_manager.get_job(job_id) if job_id else None
        if stream_job and stream_job.result_state:
            state = stream_job.result_state
        return _render_operations_page(
            request,
            state,
            error_state=state.error_state,
            stream_job=stream_job.snapshot() if stream_job else None,
            selected_job_id=job_id,
        )

    @app.post("/operations/run", response_class=HTMLResponse)
    async def operations_run(request: FastAPIRequest):
        await _validate_csrf(request)
        form = await request.form()
        host = str(form.get("host") or "") or None
        hosts = [str(value) for value in form.getlist("hosts") if str(value)]
        all_hosts = _is_truthy(form.get("all_hosts"))
        git_remote = _is_truthy(form.get("git_remote"))
        action = str(form.get("action") or "")
        command = str(form.get("command") or "") or None
        dry_run = _is_truthy(form.get("dry_run"))
        verbose = _is_truthy(form.get("verbose"))
        confirm_live = _is_truthy(form.get("confirm_live"))
        stream = _is_truthy(form.get("stream"))
        selected_hosts = hosts if hosts else ([host] if host else [])

        with inspection_scope():
            state = load_operations_state(host=host, selected_hosts=selected_hosts)
        requires_confirmation = (
            not dry_run and str(action or "").strip().lower() != "git-status"
        )
        if requires_confirmation and not confirm_live:
            error_state = build_error_state(
                ValidationError(
                    "Live operations require confirmation. Leave dry-run enabled or tick the confirmation checkbox before running changes."
                ),
                path="/operations/run",
            )
            return _render_operations_page(request, state, error_state=error_state)

        try:
            validate_operation_request(
                action,
                state,
                command=command,
                hosts=hosts,
                all_hosts=all_hosts,
                host=host,
                git_remote=git_remote,
            )
        except ValidationError as exc:
            error_state = build_error_state(exc, path="/operations/run")
            return _render_operations_page(request, state, error_state=error_state)

        if stream:
            job = start_streamed_operation(
                action,
                host=host,
                hosts=hosts,
                all_hosts=all_hosts,
                command=command,
                dry_run=dry_run,
                verbose=verbose,
                **({"git_remote": True} if git_remote else {}),
                **({"manager": stream_manager} if bound_context is not None else {}),
            )
            snapshot = job.snapshot()
            flash = _store_flash(
                "operations",
                state=state,
                stream_job=snapshot,
                selected_job_id=snapshot.get("job_id"),
            )
            return _redirect(
                "/operations",
                job_id=snapshot.get("job_id"),
                flash=flash,
                host=host,
            )

        from starlette.concurrency import run_in_threadpool

        job = await run_in_threadpool(
            stream_manager.start_job,
            action=action,
            scope=", ".join(selected_hosts) or "current host",
            dry_run=dry_run,
            selected_hosts=selected_hosts,
            inline=True,
            runner=lambda emit: run_operation_action(
                action,
                host=host,
                hosts=hosts,
                all_hosts=all_hosts,
                command=command,
                dry_run=dry_run,
                verbose=verbose,
                **({"git_remote": True} if git_remote else {}),
            ),
        )
        if job.result_state is None or job.status == "recovery-required":
            flash = _store_flash(
                "operations",
                state=state,
                stream_job=job.snapshot(),
                selected_job_id=job.job_id,
            )
            return _redirect("/operations", job_id=job.job_id, flash=flash, host=host)
        state = job.result_state
        flash = _store_flash("operations", state=state)
        return _redirect("/operations", flash=flash, host=host)

    @app.get("/operations/execution/{identifier}/receipt")
    def shared_execution_receipt(identifier: str):
        return execution_receipt(identifier)

    @app.post("/operations/execution/{identifier}/cancel")
    async def shared_execution_cancel(request: FastAPIRequest, identifier: str):
        await _validate_csrf(request)
        request_execution_cancel(identifier)
        return _redirect("/operations")

    @app.get("/operations/jobs/{job_id}/events")
    def operations_stream_events(request: FastAPIRequest, job_id: str):
        if stream_manager.get_job(job_id) is None:
            raise HTTPException(status_code=404, detail="Operation job not found")
        raw_cursor = str(request.headers.get("last-event-id") or "").strip()
        try:
            after_event_id = int(raw_cursor) if raw_cursor else None
        except ValueError:
            after_event_id = None
        stream = (
            stream_manager.event_stream(job_id, after_event_id=after_event_id)
            if after_event_id is not None
            else stream_manager.event_stream(job_id)
        )

        def authenticated_stream():
            for event in stream:
                if not auth.authenticate(*_credentials(request))[0]:
                    break
                yield event

        return StreamingResponse(authenticated_stream(), media_type="text/event-stream")

    @app.post("/operations/jobs/{job_id}/cancel", response_class=HTMLResponse)
    async def operations_cancel_job(request: FastAPIRequest, job_id: str):
        await _validate_csrf(request)
        job = stream_manager.cancel_job(job_id)
        if job is None:
            error_state = build_error_state(
                ValidationError("Job not found."),
                path=f"/operations/jobs/{job_id}/cancel",
                detail=f"No persisted operation job matched id '{job_id}'.",
            )
            state = load_operations_state()
            return _render_operations_page(request, state, error_state=error_state)
        state = job.result_state or load_operations_state(
            selected_hosts=list(job.selected_hosts)
        )
        flash = _store_flash(
            "operations",
            state=state,
            stream_job=job.snapshot(),
            selected_job_id=job_id,
        )
        return _redirect("/operations", job_id=job_id, flash=flash)

    @app.post("/operations/jobs/{job_id}/reconcile", response_class=HTMLResponse)
    async def operations_reconcile_job(request: FastAPIRequest, job_id: str):
        await _validate_csrf(request)
        form = await request.form()
        if str(form.get("confirmed") or "") != "yes":
            raise ValidationError(
                "Confirm that local and remote effects have been inspected and reconciled."
            )
        stream_manager.acknowledge_recovery(job_id)
        return _redirect(f"/operations/jobs/{job_id}")

    @app.get("/operations/jobs/{job_id}", response_class=HTMLResponse)
    def operations_job_detail(request: FastAPIRequest, job_id: str):
        job = stream_manager.get_job(job_id)
        if job is None:
            error_state = build_error_state(
                ValidationError("Job not found."),
                path=f"/operations/jobs/{job_id}",
                detail=f"No persisted operation job matched id '{job_id}'.",
            )
            return render(
                request,
                "error_page.html",
                status_code=404,
                page_title="Operation job not found",
                error_state=error_state,
                active_path="/operations",
            )
        snapshot = job.snapshot()
        return render(
            request,
            "operations_job_detail.html",
            page_title=f"Job {job_id}",
            page_subtitle=f"{snapshot.get('action')}: {snapshot.get('scope')}",
            active_path="/operations",
            job=snapshot,
            page_feedback=_job_feedback(snapshot),
            selected_job_id=job_id,
        )

    @app.get("/api/config/schemas")
    def configuration_schemas(kind: NullableText = None, version: int = 1):
        from dotcli.config_schemas import schema_catalog

        try:
            return schema_catalog(kind, version=version)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None

    @app.get("/api/config/validate")
    def configuration_validation(kind: NullableText = None, version: int = 1):
        from dotcli.config_schemas import inspect_configurations

        try:
            result = inspect_configurations(kind, version=version)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
        status = (
            422 if result["invalid_count"] else 200 if result["valid_count"] else 404
        )
        return JSONResponse(result, status_code=status)

    @app.get("/api/config/effective")
    def configuration_effective(
        host: NullableText = None, context: NullableText = None
    ):
        from dotcli.effective_config import inspect_effective_configuration

        result = inspect_effective_configuration(host, context)
        status = {
            "valid": 200,
            "not_found": 404,
            "changed": 409,
            "conflict": 409,
            "invalid": 422,
        }[result["status"]]
        return JSONResponse(result, status_code=status)

    @app.get("/api/config/desired")
    def configuration_desired(host: NullableText = None, context: NullableText = None):
        from dotcli.desired_state import inspect_desired_state

        result = inspect_desired_state(host, context)
        status = {
            "valid": 200,
            "not_found": 404,
            "changed": 409,
            "conflict": 409,
            "invalid": 422,
        }[result["status"]]
        return JSONResponse(result, status_code=status)

    def deployment_preview(host, context, force, *, diff):
        from dotcli.deployment_plan import inspect_deployment_plan

        result = inspect_deployment_plan(host, context, force=force, diff=diff)
        status = {
            "valid": 200,
            "not_found": 404,
            "changed": 409,
            "conflict": 409,
            "invalid": 422,
        }[result["status"]]
        return JSONResponse(
            result, status_code=status, headers={"Cache-Control": "no-store"}
        )

    @app.get("/api/deployment/plan")
    def deployment_plan(
        host: NullableText = None, context: NullableText = None, force: bool = False
    ):
        return deployment_preview(host, context, force, diff=False)

    @app.get("/api/deployment/diff")
    def deployment_diff(
        host: NullableText = None, context: NullableText = None, force: bool = False
    ):
        return deployment_preview(host, context, force, diff=True)

    @app.get("/api/deployment/verify")
    def deployment_verify(host: NullableText = None, context: NullableText = None):
        from dotcli.deployment_verification import verify_deployment

        result = verify_deployment(host, context)
        status = {
            "verified": 200,
            "not_found": 404,
            "changed": 409,
            "conflict": 409,
            "drift": 409,
            "invalid": 422,
            "incomplete": 422,
        }[result["status"]]
        return JSONResponse(
            result, status_code=status, headers={"Cache-Control": "no-store"}
        )

    @app.post("/api/deployment/reconcile")
    async def deployment_reconcile(request: FastAPIRequest):
        from dotcli.deployment_plan import StaleDeploymentPlan
        from dotcli.deployment_reconciliation import reconcile_deployment
        from dotcli.errors import ExternalServiceError

        await _validate_csrf(request)
        form = await request.form()
        if not _is_truthy(form.get("confirm_apply")):
            return JSONResponse({"status": "confirmation_required"}, status_code=422)
        try:
            with coordinated_execution("web", "reconcile", contract_action="reconcile"):
                result = reconcile_deployment(
                    str(form.get("host") or "") or None,
                    str(form.get("context") or "") or None,
                    force=_is_truthy(form.get("force")),
                    approved=True,
                )
        except (ValidationError, StaleDeploymentPlan):
            return JSONResponse(
                {"status": "conflict", "detail": "Deployment must be reviewed again."},
                status_code=409,
            )
        except (ExternalServiceError, OSError, ValueError, RuntimeError):
            return JSONResponse(
                {
                    "status": "failed",
                    "detail": "Native reconciliation did not complete; inspect execution and transaction status.",
                },
                status_code=500,
            )
        return JSONResponse(result, headers={"Cache-Control": "no-store"})

    @app.get("/api/git/recovery")
    def git_recovery_inspect():
        from dotcli.git_recovery import inspect_recovery

        try:
            result = inspect_recovery()
        except (ValidationError, OSError, ValueError):
            return JSONResponse(
                {"status": "invalid", "detail": "Git recovery inspection refused."},
                status_code=409,
                headers={"Cache-Control": "no-store"},
            )
        return JSONResponse(result, headers={"Cache-Control": "no-store"})

    @app.post("/api/git/continue")
    async def git_recovery_continue(request: FastAPIRequest):
        from starlette.concurrency import run_in_threadpool

        from dotcli.execution_progress import declare_plan, execute_unit
        from dotcli.git_recovery import continue_recovery, validate_review

        await _validate_csrf(request)
        form = await request.form()
        if not _is_truthy(form.get("confirm_continue")):
            return JSONResponse(
                {"status": "confirmation_required"},
                status_code=422,
                headers={"Cache-Control": "no-store"},
            )
        review = str(form.get("review") or "")

        def execute():
            with coordinated_execution(
                "web", "git", contract_action="git-continue"
            ) as lease:
                declare_plan(("local", 1))
                result = execute_unit(
                    "local",
                    lambda: continue_recovery(review, approved=True),
                    succeeded=lambda value: value["status"] == "completed",
                )
                if result["status"] != "completed":
                    lease.outcome = "error"
                    lease.exit_code = 5
                return result

        try:
            validate_review(review, approved=True)
            # Keep the request loop available for execution-status/cancel requests.
            result = await run_in_threadpool(execute)
        except (ValidationError, OSError, ValueError):
            return JSONResponse(
                {
                    "status": "conflict",
                    "detail": "Git recovery requires a fresh review.",
                },
                status_code=409,
                headers={"Cache-Control": "no-store"},
            )
        return JSONResponse(
            result,
            status_code=200 if result["status"] == "completed" else 409,
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/diagnostics", response_class=HTMLResponse)
    def diagnostics(
        request: FastAPIRequest, host: NullableText = None, context: NullableText = None
    ):
        state = load_diagnostics_state(host=host, context=context)
        return render(
            request,
            "diagnostics.html",
            page_title="Diagnostics",
            page_subtitle=f"{state.current_host}:{state.context}",
            state=state,
            page_feedback=_diagnostics_feedback(state),
            active_path="/diagnostics",
        )

    # Register last so untrusted requests cannot reach authentication or forms.
    app.add_middleware(WebSecurityMiddleware, allowed_hosts=allowed_hosts)
    return app
