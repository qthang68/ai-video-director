from datetime import UTC, datetime, timedelta

import pytest

from orchestration.render_job_repository import JobRepositoryError, RenderJobRepository
from orchestration.render_worker_fencing import WorkerFencing
from orchestration.render_worker_lease import WorkerLeaseManager


@pytest.fixture
def env(tmp_path):
    repo = RenderJobRepository(tmp_path / "jobs.sqlite3")
    j = repo.create_job(
        project_id="p", scene_id="s", provider="mock", model="test", request={}
    )["job_id"]
    repo.transition(j, "QUEUED")
    claim = WorkerLeaseManager(repo).claim_next("worker")
    return repo, j, claim, WorkerFencing(repo)


def test_valid_lease_updates(env):
    assert (
        env[3].transition(env[1], env[2]["lease_token"], "RUNNING")["status"]
        == "RUNNING"
    )


def test_wrong_token_rejected(env):
    with pytest.raises(JobRepositoryError):
        env[3].transition(env[1], "wrong", "RUNNING")


def test_expired_token_rejected(env):
    with env[0].connection() as db:
        db.execute(
            "UPDATE render_job_leases SET expires_at=?",
            ((datetime.now(UTC) - timedelta(seconds=1)).isoformat(),),
        )
    with pytest.raises(JobRepositoryError):
        env[3].transition(env[1], env[2]["lease_token"], "RUNNING")


def test_illegal_transition_rejected(env):
    with pytest.raises(JobRepositoryError):
        env[3].transition(env[1], env[2]["lease_token"], "COMPLETED")


def test_rejected_update_has_no_event(env):
    before = len(env[0].events(env[1]))
    with pytest.raises(JobRepositoryError):
        env[3].transition(env[1], "wrong", "RUNNING")
    assert len(env[0].events(env[1])) == before


def test_expired_lease_inspected_without_requeue(env):
    with env[0].connection() as db:
        db.execute(
            "UPDATE render_job_leases SET expires_at=?",
            ((datetime.now(UTC) - timedelta(seconds=1)).isoformat(),),
        )
    assert env[3].inspect_crashed("p")[0]["safe_to_resubmit"] is False
    assert env[0].get_job(env[1])["status"] == "SUBMITTING"
