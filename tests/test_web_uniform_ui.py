from pathlib import Path

from fastapi.testclient import TestClient

from dotcli.web.app import create_app


def test_hosts_page_renders_uniform_feedback_banner() -> None:
    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )
    response = client.get("/hosts")
    assert response.status_code == 200
    assert "feedback-banner" in response.text
    assert "Host inventory" in response.text


def test_operations_page_renders_uniform_feedback_banner() -> None:
    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )
    response = client.get("/operations")
    assert response.status_code == 200
    assert "Operation controls" in response.text
    assert "feedback-banner" in response.text


def test_job_detail_page_renders_job_feedback_banner() -> None:
    import threading
    import time

    from dotcli.web.operations_stream import OperationStreamJob, stream_manager

    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )
    job = OperationStreamJob(
        job_id="banner-job",
        action="git-status",
        scope="current host",
        dry_run=True,
        selected_hosts=[],
        status="success",
        summary="Completed for 1 target(s).",
        lines=["Started job"],
        created_at=time.time() - 2,
        completed_at=time.time(),
    )
    stream_manager._jobs[job.job_id] = job
    stream_manager._events[job.job_id] = (
        stream_manager._events.get(job.job_id) or __import__("collections").deque()
    )
    stream_manager._conditions[job.job_id] = (
        stream_manager._conditions.get(job.job_id) or threading.Condition()
    )

    response = client.get(f"/operations/jobs/{job.job_id}")
    assert response.status_code == 200
    assert "Persisted job details" in response.text
    assert "Duration" in response.text


def test_web_pages_render_mobile_navigation_markup() -> None:
    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )
    response = client.get("/")
    assert response.status_code == 200
    assert "mobile-nav" in response.text
    assert "mobile-nav__summary" in response.text
    assert "mobile-nav__links" in response.text


def test_mobile_styles_target_narrow_viewports() -> None:
    css_text = (
        Path(__file__).resolve().parents[1] / "dotcli" / "web" / "static" / "app.css"
    ).read_text(encoding="utf-8")
    assert ".mobile-header" in css_text
    assert ".mobile-nav__summary" in css_text
    assert "@media (max-width: 980px)" in css_text
    assert "@media (max-width: 720px)" in css_text
