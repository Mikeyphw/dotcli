from fastapi.testclient import TestClient

from dotcli.web.app import create_app
from dotcli.web.operations_stream import OperationStreamJob, OperationStreamManager


def test_recent_job_snapshot_includes_timestamps_and_duration(monkeypatch, tmp_path):
    history_path = tmp_path / "operations-history.json"
    monkeypatch.setattr(
        "dotcli.web.operations_stream.OPERATIONS_HISTORY_PATH", history_path
    )

    manager = OperationStreamManager()
    job = OperationStreamJob(
        job_id="job-123",
        action="rsync-sync",
        scope="alpha",
        dry_run=False,
        selected_hosts=["alpha", "beta"],
        status="success",
        summary="Completed successfully",
        lines=["line 1"],
        created_at=100.0,
        completed_at=105.25,
    )
    manager._jobs[job.job_id] = job
    snapshot = manager.recent_jobs(limit=1)[0]

    assert snapshot["started_at"]
    assert snapshot["finished_at"]
    assert snapshot["duration_seconds"] == 5.25
    assert snapshot["duration_text"] == "5.2s"
    assert snapshot["mode"] == "live"
    assert snapshot["target_count"] == 2


def test_operations_job_detail_page_renders(monkeypatch):
    manager = OperationStreamManager()
    job = OperationStreamJob(
        job_id="job-view",
        action="git-status",
        scope="current host",
        dry_run=True,
        selected_hosts=[],
        status="success",
        summary="Git status completed",
        lines=["scanning repo", "clean"],
        created_at=100.0,
        completed_at=101.0,
    )
    manager._jobs[job.job_id] = job
    monkeypatch.setattr("dotcli.web.operations_stream.stream_manager", manager)
    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )

    response = client.get("/operations/jobs/job-view")

    assert response.status_code == 200
    assert "Operation job" in response.text
    assert "Git status completed" in response.text
    assert "Duration" in response.text
    assert "clean" in response.text


def test_operations_job_detail_page_missing_job(monkeypatch):
    manager = OperationStreamManager()
    monkeypatch.setattr("dotcli.web.operations_stream.stream_manager", manager)
    client = TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)
    )

    response = client.get("/operations/jobs/missing-job")

    assert response.status_code == 404
    assert "Operation job not found" in response.text
    assert "No persisted operation job matched id" in response.text
