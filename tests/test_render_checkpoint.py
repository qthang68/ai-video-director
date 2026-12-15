from datetime import UTC, datetime, timedelta

import pytest

from orchestration.render_checkpoint import RenderCheckpoint
from orchestration.render_job_repository import JobRepositoryError, RenderJobRepository
from orchestration.render_worker_lease import WorkerLeaseManager


@pytest.fixture
def env(tmp_path):
    repo = RenderJobRepository(tmp_path / "jobs.sqlite3")
    leases = WorkerLeaseManager(repo)
    checkpoint = RenderCheckpoint(repo)
    return repo, leases, checkpoint


def claimed(env, project="p1"):
    repo, leases, _ = env
    job = repo.create_job(
        project_id=project,
        scene_id="scene_001",
        provider="mock",
        model="test",
        request={"scene": 1},
    )
    repo.transition(job["job_id"], "QUEUED")
    lease = leases.claim_next("worker1", project_id=project)
    return job["job_id"], lease


def expire(env, job_id):
    with env[0].connection() as db:
        db.execute(
            "UPDATE render_job_leases SET expires_at=? WHERE job_id=?",
            ((datetime.now(UTC) - timedelta(seconds=5)).isoformat(), job_id),
        )


def test_no_expired_leases(env):
    claimed(env)
    assert env[2].inspect() == []


def test_expired_requires_reconciliation(env):
    job, _ = claimed(env)
    expire(env, job)
    item = env[2].inspect()[0]
    assert item["action"] == "RECONCILE_PROVIDER" and item["safe_to_resubmit"] is False


def test_inspection_never_requeues(env):
    job, _ = claimed(env)
    expire(env, job)
    env[2].inspect()
    assert env[0].get_job(job)["status"] == "SUBMITTING"


def test_review_event_idempotent(env):
    job, _ = claimed(env)
    expire(env, job)
    assert env[2].record_review_required(job)
    assert not env[2].record_review_required(job)
    assert len(env[2].events(job)) == 1


def test_live_lease_cannot_be_marked(env):
    job, _ = claimed(env)
    with pytest.raises(JobRepositoryError, match="not expired"):
        env[2].record_review_required(job)


def test_project_isolation(env):
    a, _ = claimed(env, "p1")
    b, _ = claimed(env, "p2")
    expire(env, a)
    expire(env, b)
    assert [x["job_id"] for x in env[2].inspect("p1")] == [a]


def test_reopen_preserves_recovery_event(env):
    job, _ = claimed(env)
    expire(env, job)
    env[2].record_review_required(job)
    other = RenderCheckpoint(RenderJobRepository(env[0].database))
    assert len(other.events(job)) == 1


def test_completed_job_not_changed(env):
    repo, _, cp = env
    job = repo.create_job(
        project_id="p", scene_id="s", provider="mock", model="test", request={}
    )
    for state in (
        "QUEUED",
        "SUBMITTING",
        "RUNNING",
        "DOWNLOADING",
        "VALIDATING",
        "COMPLETED",
    ):
        repo.transition(job["job_id"], state)
    assert cp.inspect() == []
    assert repo.get_job(job["job_id"])["status"] == "COMPLETED"
