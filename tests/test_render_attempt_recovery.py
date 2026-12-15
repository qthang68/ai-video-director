from datetime import UTC, datetime, timedelta

import pytest

from orchestration.render_attempt_recovery import AttemptRecovery
from orchestration.render_attempt_repository import RenderAttemptRepository
from orchestration.render_job_repository import JobRepositoryError, RenderJobRepository
from orchestration.render_worker_lease import WorkerLeaseManager


@pytest.fixture
def env(tmp_path):
    repo = RenderJobRepository(tmp_path / "jobs.sqlite3")
    j = repo.create_job(
        project_id="p", scene_id="s", provider="mock", model="test", request={}
    )["job_id"]
    attempts = RenderAttemptRepository(repo)
    aid = attempts.create(j)
    return repo, j, aid, AttemptRecovery(repo)


def test_unresolved_blocks_retry(env):
    assert not env[3].inspect(env[2])["retry_authorized"]


def test_no_evidence_requires_review(env):
    assert "MISSING_OR_STALE_EVIDENCE" in env[3].inspect(env[2])["reasons"]


def test_expired_lease_does_not_requeue(env):
    repo, j, aid, recovery = env
    repo.transition(j, "QUEUED")
    WorkerLeaseManager(repo).claim_next("worker")
    with repo.connection() as db:
        db.execute(
            "UPDATE render_job_leases SET expires_at=? WHERE job_id=?",
            ((datetime.now(UTC) - timedelta(seconds=1)).isoformat(), j),
        )
    assert recovery.inspect(aid)["expired_lease"]
    assert repo.get_job(j)["status"] == "SUBMITTING"


def test_review_audit_persists(env):
    env[3].audit_review(env[2])
    assert (
        len(AttemptRecovery(RenderJobRepository(env[0].database)).history(env[2])) == 1
    )


def test_unknown_attempt_rejected(env):
    with pytest.raises(JobRepositoryError):
        env[3].inspect("missing")


def test_audit_does_not_mutate_job(env):
    before = env[0].get_job(env[1])["status"]
    env[3].audit_review(env[2])
    assert env[0].get_job(env[1])["status"] == before


def test_attempt_state_reported(env):
    assert env[3].inspect(env[2])["attempt_state"] == "CREATED"


def test_no_automatic_resubmission(env):
    assert env[3].audit_review(env[2])["safe_to_resubmit"] is False
