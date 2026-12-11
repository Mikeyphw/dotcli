from fastapi.testclient import TestClient

from dotcli.web.app import create_app
from dotcli.web.state import (
    BinariesPageState,
    BinaryRow,
    CompletionRow,
    CompletionsPageState,
    DiagnosticsPageState,
    OperationActionResult,
    OperationHostRow,
    OperationResultEntry,
    OperationsPageState,
    PaginationState,
    ShellAssetFamilyState,
    ShellAssetRow,
    ShellAssetsPageState,
    SymlinkApplySummary,
    SymlinkPlanRow,
    SymlinksPageState,
    ToolPageState,
    ZshPageState,
    ZshSourceRow,
    ZshToolRow,
)


def _client():
    return TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )


def _csrf(client: TestClient, path: str) -> str:
    response = client.get(path)
    assert response.status_code == 200
    token = client.cookies.get("dotcli_csrf_token")
    assert token
    return token


def _symlink_state(*, apply_summary=None, error=None):
    return SymlinksPageState(
        current_host="termux",
        available_hosts=["termux", "work"],
        selected_hosts=["termux"],
        rows=[
            SymlinkPlanRow(
                host="termux",
                scope="common",
                source="dotfiles/gitconfig",
                target="/tmp/.gitconfig",
                file_type="file",
                executable=False,
                executable_hint=False,
            )
        ],
        total_links=1,
        summary="1 links planned across 1 host(s)",
        error=error,
        apply_summary=apply_summary,
    )


def _operations_state(
    *,
    selected_hosts=None,
    result=None,
    diagnostics=None,
    recent_jobs=None,
    error_state=None,
):
    return OperationsPageState(
        current_host="termux",
        hosts=[
            OperationHostRow(host="alpha", online=True, reachable="online"),
            OperationHostRow(host="beta", online=False, reachable="offline"),
        ],
        git_available=True,
        rsync_available=True,
        selected_hosts=selected_hosts or [],
        diagnostics=diagnostics or ["Services look healthy."],
        result=result,
        recent_jobs=recent_jobs,
        error_state=error_state,
    )


def test_all_read_routes_render_with_expected_content(monkeypatch):
    monkeypatch.setattr(
        "dotcli.web.state.load_symlinks_state",
        lambda host=None, all_hosts=False: _symlink_state(),
    )
    monkeypatch.setattr(
        "dotcli.web.state.preview_symlinks_state",
        lambda host=None, all_hosts=False: _symlink_state(),
    )
    monkeypatch.setattr(
        "dotcli.web.state.load_zsh_state",
        lambda host=None, context=None: ZshPageState(
            current_host="termux",
            context="default",
            rendered_files=[(".zshrc", "source ~/.zshenv")],
            source_rows=[
                ZshSourceRow(
                    logical_name="zshrc",
                    target="~/.zshrc",
                    phase="startup",
                    category="core",
                    order=1,
                )
            ],
            tools=[
                ZshToolRow(
                    name="fzf",
                    phase="interactive",
                    order=1,
                    enabled=True,
                    available=True,
                    active_for_host=True,
                    description="finder",
                )
            ],
            diagnostics=["ok"],
        ),
    )
    monkeypatch.setattr(
        "dotcli.web.state.load_shell_assets_state",
        lambda host=None, context=None: ShellAssetsPageState(
            current_host="termux",
            context="default",
            families=[
                ShellAssetFamilyState(
                    kind="aliases",
                    count=1,
                    rows=[
                        ShellAssetRow(
                            name="gs",
                            scope="common",
                            host="termux",
                            enabled=True,
                            summary="git status alias",
                            active_for_runtime=True,
                        )
                    ],
                    inventory=["aliases.zsh"],
                    diagnostics=[],
                )
            ],
        ),
    )
    monkeypatch.setattr(
        "dotcli.web.state.load_binaries_state",
        lambda search=None, sort="name", page=1, page_size=25: BinariesPageState(
            rows=[
                BinaryRow(
                    name="rg",
                    scope="common",
                    host="termux",
                    kind="package",
                    language="rust",
                    enabled=True,
                    exists=True,
                    completion_status="ready",
                    description="ripgrep",
                )
            ],
            inventory=["rg"],
            diagnostics=[],
            search=search or "",
            sort=sort,
            pagination=PaginationState(
                page=page, page_size=page_size, total_count=1, total_pages=1
            ),
        ),
    )
    monkeypatch.setattr(
        "dotcli.web.state.load_completions_state",
        lambda search=None, sort="name", page=1, page_size=25: CompletionsPageState(
            rows=[
                CompletionRow(
                    name="_rg",
                    scope="common",
                    host="termux",
                    kind="zsh",
                    enabled=True,
                    exists=True,
                    binary="rg",
                    description="ripgrep completion",
                )
            ],
            inventory=["_rg"],
            diagnostics=[],
            search=search or "",
            sort=sort,
            pagination=PaginationState(
                page=page, page_size=page_size, total_count=1, total_pages=1
            ),
        ),
    )
    monkeypatch.setattr(
        "dotcli.web.state.load_tools_state",
        lambda host=None, context=None, search=None, sort="name", page=1, page_size=25: ToolPageState(
            current_host="termux",
            context="default",
            rows=[
                ZshToolRow(
                    name="fzf",
                    phase="interactive",
                    order=1,
                    enabled=True,
                    available=True,
                    active_for_host=True,
                    description="finder",
                )
            ],
            diagnostics=[],
            search=search or "",
            sort=sort,
            pagination=PaginationState(
                page=page, page_size=page_size, total_count=1, total_pages=1
            ),
        ),
    )
    monkeypatch.setattr(
        "dotcli.web.state.load_diagnostics_state",
        lambda host=None, context=None: DiagnosticsPageState(
            current_host="termux",
            context="default",
            messages=["All checks passed."],
            warning_state=None,
        ),
    )

    client = _client()

    checks = [
        ("/", "Known hosts"),
        ("/hosts?search=work&sort=user&page=1&page_size=25", "host, user, IP"),
        ("/symlinks", "Build symlink plan"),
        ("/zsh", "Rendered files"),
        ("/shell-assets", "Aliases"),
        ("/binaries?search=rg&sort=language&page=1&page_size=25", "Binary rows"),
        ("/completions?search=rg&sort=binary&page=1&page_size=25", "Completion rows"),
        ("/tools?search=fzf&sort=phase&page=1&page_size=25", "Tool rows"),
        ("/operations", "Run operation"),
        ("/diagnostics", "Shared service diagnostics"),
    ]

    for path, expected in checks:
        response = client.get(path)
        assert response.status_code == 200, path
        assert expected in response.text, path


def test_symlink_preview_and_apply_flow_with_csrf(monkeypatch):
    monkeypatch.setattr(
        "dotcli.web.state.load_symlinks_state",
        lambda host=None, all_hosts=False: _symlink_state(),
    )
    monkeypatch.setattr(
        "dotcli.web.state.preview_symlinks_state",
        lambda host=None, all_hosts=False: _symlink_state(),
    )
    monkeypatch.setattr(
        "dotcli.web.state.apply_symlinks_state",
        lambda host=None, all_hosts=False, force=False, **kwargs: _symlink_state(
            apply_summary=SymlinkApplySummary(
                created=1, skipped=0, errors=0, backups=1, error_messages=[]
            ),
        ),
    )

    client = _client()
    token = _csrf(client, "/symlinks")

    preview = client.post(
        "/symlinks/preview",
        data={"csrf_token": token, "host": "termux", "all_hosts": "0"},
    )
    assert preview.status_code == 200
    assert "Planned links" in preview.text
    assert "/tmp/.gitconfig" in preview.text

    apply_response = client.post(
        "/symlinks/apply",
        data={
            "csrf_token": token,
            "host": "termux",
            "confirm_apply": "1",
            "force": "1",
            "preview_id": "preview-test",
            "plan_digest": "digest-test",
        },
    )
    assert apply_response.status_code == 200
    assert "Apply result" in apply_response.text
    assert "Backups" in apply_response.text


def test_operations_non_stream_post_and_history_render(monkeypatch):
    monkeypatch.setattr("dotcli.web.state._operation_hosts", lambda: ["alpha", "beta"])
    result = OperationActionResult(
        action="rsync sync",
        scope="selected",
        ok=True,
        dry_run=True,
        entries=[
            OperationResultEntry(target="alpha", ok=True, output="preview alpha"),
            OperationResultEntry(target="beta", ok=True, output="preview beta"),
        ],
        selected_hosts=["alpha", "beta"],
        summary="Completed for 2 target(s).",
    )
    recent_jobs = [
        {
            "job_id": "job-1",
            "action": "rsync sync",
            "scope": "selected",
            "status": "success",
            "mode": "dry-run",
            "summary": "Completed for 2 target(s).",
            "started_at": "2026-06-13T12:00:00+00:00",
            "finished_at": "2026-06-13T12:00:03+00:00",
            "duration_text": "3.0s",
            "target_count": 2,
        }
    ]
    monkeypatch.setattr(
        "dotcli.web.state.run_operation_action",
        lambda action, host=None, hosts=None, all_hosts=False, command=None, dry_run=True, verbose=False: _operations_state(
            selected_hosts=hosts or [],
            result=result,
            recent_jobs=recent_jobs,
        ),
    )

    client = _client()
    token = _csrf(client, "/operations")

    response = client.post(
        "/operations/run",
        data={
            "csrf_token": token,
            "action": "rsync-sync",
            "hosts": ["alpha", "beta"],
            "dry_run": "1",
            "verbose": "1",
        },
    )

    assert response.status_code == 200
    assert "preview alpha" in response.text
    assert "Recent jobs" in response.text
    assert "3.0s" in response.text


def test_operations_stream_events_and_job_detail_routes(monkeypatch):
    class FakeJob:
        def __init__(self):
            self.job_id = "job-stream-1"

        def snapshot(self):
            return {
                "job_id": self.job_id,
                "action": "rsync sync",
                "scope": "selected",
                "status": "running",
                "mode": "dry-run",
                "summary": "Streaming now",
                "lines": ["line one", "line two"],
                "selected_hosts": ["alpha"],
                "target_count": 1,
                "started_at": "2026-06-13T12:00:00+00:00",
                "finished_at": None,
                "duration_seconds": None,
                "duration_text": "—",
                "result": None,
            }

    class FakeManager:
        def recent_jobs(self, limit=10):
            return [FakeJob().snapshot()]

        def event_stream(self, job_id):
            yield "data: line one\n\n"
            yield "data: done\n\n"

        def get_job(self, job_id):
            return FakeJob() if job_id == "job-stream-1" else None

    monkeypatch.setattr(
        "dotcli.web.operations_stream.start_streamed_operation",
        lambda action, host=None, hosts=None, all_hosts=False, command=None, dry_run=True, verbose=False: FakeJob(),
    )
    monkeypatch.setattr("dotcli.web.operations_stream.stream_manager", FakeManager())
    monkeypatch.setattr(
        "dotcli.web.state.load_operations_state",
        lambda host=None, selected_hosts=None: _operations_state(
            selected_hosts=selected_hosts or []
        ),
    )

    client = _client()
    token = _csrf(client, "/operations")

    post_response = client.post(
        "/operations/run",
        data={
            "csrf_token": token,
            "action": "rsync-sync",
            "hosts": ["alpha"],
            "dry_run": "1",
            "stream": "1",
        },
    )
    assert post_response.status_code == 200
    assert "Streaming now" in post_response.text
    assert "job-stream-1" in post_response.text

    events = client.get("/operations/jobs/job-stream-1/events")
    assert events.status_code == 200
    assert "line one" in events.text
    assert "done" in events.text

    detail = client.get("/operations/jobs/job-stream-1")
    assert detail.status_code == 200
    assert "Operation job" in detail.text
    assert "line two" in detail.text
    assert "selected" in detail.text


def test_operations_job_detail_404_renders_friendly_page(monkeypatch):
    class MissingManager:
        def recent_jobs(self, limit=10):
            return []

        def event_stream(self, job_id):
            if False:
                yield ""

        def get_job(self, job_id):
            return None

    monkeypatch.setattr("dotcli.web.operations_stream.stream_manager", MissingManager())

    client = _client()
    response = client.get("/operations/jobs/missing-job")
    assert response.status_code == 404
    assert "Operation job not found" in response.text
    assert "Suggested next steps" in response.text
