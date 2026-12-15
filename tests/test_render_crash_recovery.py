from datetime import UTC, datetime, timedelta

from orchestration.render_job_repository import RenderJobRepository
from orchestration.render_worker_fencing import WorkerFencing
from orchestration.render_worker_lease import WorkerLeaseManager


def test_reopen_preserves_unresolved_job(tmp_path):
    db = tmp_path / "jobs.sqlite3"
    repo = RenderJobRepository(db)
    j = repo.create_job(
        project_id="p", scene_id="s", provider="mock", model="test", request={}
    )["job_id"]
    repo.transition(j, "QUEUED")
    claim = WorkerLeaseManager(repo).claim_next("w")
    with repo.connection() as con:
        con.execute(
            "UPDATE render_job_leases SET expires_at=?",
            ((datetime.now(UTC) - timedelta(seconds=1)).isoformat(),),
        )
    reopened = RenderJobRepository(db)
    assert WorkerFencing(reopened).inspect_crashed()[0]["job_id"] == j
    assert reopened.get_job(j)["status"] == "SUBMITTING"


def test_reopen_does_not_duplicate_job(tmp_path):
    db = tmp_path / "jobs.sqlite3"
    repo = RenderJobRepository(db)
    job = repo.create_job(
        project_id="p", scene_id="s", provider="mock", model="test", request={}
    )
    reopened = RenderJobRepository(db)
    assert (
        reopened.create_job(
            project_id="p", scene_id="s", provider="mock", model="test", request={}
        )["job_id"]
        == job["job_id"]
    )
