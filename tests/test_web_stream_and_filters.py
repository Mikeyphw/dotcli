from fastapi.testclient import TestClient

from dotcli.web.app import create_app
from dotcli.web.state import (
    BinariesPageState,
    BinaryRow,
    CompletionRow,
    CompletionsPageState,
    PaginationState,
    ToolPageState,
    ZshToolRow,
)


def test_hosts_page_supports_server_side_search_and_sort(monkeypatch):
    monkeypatch.setattr(
        "dotcli.web.state.load_hosts_state",
        lambda host=None, search=None, sort="host", page=1, page_size=25: type(
            "HostsState",
            (),
            {
                "current_host": "termux",
                "rows": [
                    {
                        "host": "work",
                        "user": "alice",
                        "ip": "10.0.0.2",
                        "enabled": "yes",
                    }
                ],
                "known_hosts": ["work"],
                "search": search or "",
                "sort": sort,
                "pagination": PaginationState(
                    page=page, page_size=page_size, total_count=1, total_pages=1
                ),
            },
        )(),
    )

    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )
    response = client.get("/hosts?search=alice&sort=user")
    assert response.status_code == 200
    assert 'value="alice"' in response.text
    assert 'option value="user" selected' in response.text


def test_tools_page_supports_server_side_search_and_sort(monkeypatch):
    monkeypatch.setattr(
        "dotcli.web.state.load_tools_state",
        lambda host=None, context=None, search=None, sort="name", page=1, page_size=25: ToolPageState(
            current_host="termux",
            context="default",
            rows=[
                ZshToolRow(
                    name="fzf",
                    phase="interactive",
                    order=20,
                    enabled=True,
                    available=True,
                    active_for_host=True,
                    description="finder",
                )
            ],
            diagnostics=["ok"],
            search=search or "",
            sort=sort,
            pagination=PaginationState(
                page=page, page_size=page_size, total_count=1, total_pages=1
            ),
        ),
    )

    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )
    response = client.get("/tools?search=fzf&sort=phase")
    assert response.status_code == 200
    assert 'value="fzf"' in response.text
    assert 'option value="phase" selected' in response.text


def test_binaries_page_supports_server_side_search_and_sort(monkeypatch):
    monkeypatch.setattr(
        "dotcli.web.state.load_binaries_state",
        lambda search=None, sort="name", page=1, page_size=25: BinariesPageState(
            rows=[
                BinaryRow(
                    name="rg",
                    scope="common",
                    host="",
                    kind="script",
                    language="python",
                    enabled=True,
                    exists=True,
                    completion_status="ready",
                    description="ripgrep wrapper",
                )
            ],
            inventory=["script: common: rg"],
            diagnostics=["ok"],
            search=search or "",
            sort=sort,
            pagination=PaginationState(
                page=page, page_size=page_size, total_count=1, total_pages=1
            ),
        ),
    )

    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )
    response = client.get("/binaries?search=rg&sort=language")
    assert response.status_code == 200
    assert 'value="rg"' in response.text
    assert 'option value="language" selected' in response.text


def test_completions_page_supports_server_side_search_and_sort(monkeypatch):
    monkeypatch.setattr(
        "dotcli.web.state.load_completions_state",
        lambda search=None, sort="name", page=1, page_size=25: CompletionsPageState(
            rows=[
                CompletionRow(
                    name="_rg",
                    scope="common",
                    host="",
                    kind="zsh",
                    enabled=True,
                    exists=True,
                    binary="rg",
                    description="ripgrep completion",
                )
            ],
            inventory=["zsh: common: _rg"],
            diagnostics=["ok"],
            search=search or "",
            sort=sort,
            pagination=PaginationState(
                page=page, page_size=page_size, total_count=1, total_pages=1
            ),
        ),
    )

    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )
    response = client.get("/completions?search=rg&sort=binary")
    assert response.status_code == 200
    assert 'value="rg"' in response.text
    assert 'option value="binary" selected' in response.text


def test_operations_stream_route_returns_sse_updates(monkeypatch):
    monkeypatch.setattr("dotcli.web.state._operation_hosts", lambda: ["alpha"])

    def fake_start(action, **kwargs):
        class Job:
            def snapshot(self):
                return {
                    "job_id": "job123",
                    "action": action,
                    "scope": "alpha",
                    "dry_run": True,
                    "selected_hosts": ["alpha"],
                    "status": "running",
                    "summary": "Starting operation...",
                    "lines": ["boot"],
                }

        return Job()

    monkeypatch.setattr(
        "dotcli.web.operations_stream.start_streamed_operation", fake_start
    )

    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )
    token = client.get("/operations").cookies.get("dotcli_csrf_token")
    response = client.post(
        "/operations/run",
        data={
            "action": "rsync-sync",
            "hosts": ["alpha"],
            "dry_run": "1",
            "stream": "1",
            "csrf_token": token,
        },
    )
    assert response.status_code == 200
    assert "Live log stream" in response.text
    assert "/operations/jobs/job123/events" in response.text

    class FakeJob:
        def snapshot(self):
            return {
                "job_id": "job123",
                "action": "rsync sync",
                "scope": "alpha",
                "dry_run": True,
                "selected_hosts": ["alpha"],
                "status": "success",
                "summary": "Completed.",
                "lines": ["boot", "done"],
            }

    monkeypatch.setattr(
        "dotcli.web.operations_stream.stream_manager.get_job", lambda job_id: FakeJob()
    )
    monkeypatch.setattr(
        "dotcli.web.operations_stream.stream_manager.event_stream",
        lambda job_id: iter(
            [
                'event: snapshot\ndata: {"job_id": "job123", "status": "running", "summary": "Starting", "lines": ["boot"]}\n\n',
                'event: message\ndata: {"type": "done", "snapshot": {"status": "success", "summary": "Completed."}}\n\n',
                'event: end\ndata: {"type": "end"}\n\n',
            ]
        ),
    )

    stream_response = client.get("/operations/jobs/job123/events")
    assert stream_response.status_code == 200
    assert "text/event-stream" in stream_response.headers["content-type"]
    assert "event: snapshot" in stream_response.text
    assert "event: end" in stream_response.text


def test_hosts_page_supports_pagination(monkeypatch):
    monkeypatch.setattr(
        "dotcli.web.state.load_hosts_state",
        lambda host=None, search=None, sort="host", page=1, page_size=25: type(
            "HostsState",
            (),
            {
                "current_host": "termux",
                "rows": [
                    {
                        "host": "work",
                        "user": "alice",
                        "ip": "10.0.0.2",
                        "enabled": "yes",
                    }
                ],
                "known_hosts": ["work"],
                "search": search or "",
                "sort": sort,
                "pagination": PaginationState(
                    page=page, page_size=page_size, total_count=51, total_pages=3
                ),
            },
        )(),
    )

    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )
    response = client.get("/hosts?search=alice&sort=user&page=2&page_size=25")
    assert response.status_code == 200
    assert "Showing 26–50 of 51" in response.text
    assert "Page 2 / 3" in response.text
