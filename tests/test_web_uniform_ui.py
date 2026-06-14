
from fastapi.testclient import TestClient

from dotcli.web.app import create_app


def test_hosts_page_renders_uniform_feedback_banner() -> None:
    client = TestClient(create_app())
    response = client.get("/hosts")
    assert response.status_code == 200
    assert "feedback-banner" in response.text
    assert "Host inventory" in response.text


def test_operations_page_renders_uniform_feedback_banner() -> None:
    client = TestClient(create_app())
    response = client.get("/operations")
    assert response.status_code == 200
    assert "Operation controls" in response.text
    assert "feedback-banner" in response.text


def test_job_detail_page_renders_job_feedback_banner() -> None:
    from dotcli.web.operations_stream import OperationStreamJob, stream_manager
    import threading
    import time

    client = TestClient(create_app())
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
    stream_manager._events[job.job_id] = stream_manager._events.get(job.job_id) or __import__("collections").deque()
    stream_manager._conditions[job.job_id] = stream_manager._conditions.get(job.job_id) or threading.Condition()

    response = client.get(f"/operations/jobs/{job.job_id}")
    assert response.status_code == 200
    assert "Persisted job details" in response.text
    assert "Duration" in response.text
