
from pathlib import Path

from dotcli.web.operations_stream import OperationStreamManager, OperationStreamJob


def test_recent_jobs_are_persisted_and_reloaded(monkeypatch, tmp_path):
    history_path = tmp_path / "operations-history.json"
    monkeypatch.setattr("dotcli.web.operations_stream.OPERATIONS_HISTORY_PATH", history_path)

    manager = OperationStreamManager()
    job = OperationStreamJob(
        job_id="job-1",
        action="rsync-sync",
        scope="alpha",
        dry_run=True,
        selected_hosts=["alpha"],
        status="success",
        summary="Completed successfully",
        lines=["line 1", "line 2"],
        completed_at=123.0,
    )
    manager._jobs[job.job_id] = job
    manager._persist_history()

    reloaded = OperationStreamManager()
    recent = reloaded.recent_jobs(limit=5)

    assert history_path.exists()
    assert recent[0]["job_id"] == "job-1"
    assert recent[0]["summary"] == "Completed successfully"
    assert recent[0]["lines"] == ["line 1", "line 2"]
