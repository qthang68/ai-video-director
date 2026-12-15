from datetime import UTC, datetime, timedelta

import pytest
from orchestration.render_reconciliation_integration import ReconciliationIntegration

from orchestration.render_job_repository import JobRepositoryError, RenderJobRepository
from orchestration.render_worker_lease import WorkerLeaseManager


@pytest.fixture
def env(tmp_path):
    repo = RenderJobRepository(tmp_path / "jobs.sqlite3")
    j = repo.create_job(
        project_id="p", scene_id="s", provider="mock", model="test", request={}
    )["job_id"]
    bridge = ReconciliationIntegration(repo)
    return repo, j, bridge


def test_no_evidence_never_authorizes(env):
    assert env[2].inspect_job(env[1])["retry_authorized"] is False


def test_unknown_evidence_never_authorizes(env):
    env[2].record_observation(
        env[1],
        provider="mock",
        provider_job_id="remote",
        observed_status="UNKNOWN",
        evidence={},
    )
    assert env[2].inspect_job(env[1])["retry_authorized"] is False


def test_failed_evidence_does_not_automatically_retry(env):
    env[2].record_observation(
        env[1],
        provider="mock",
        provider_job_id="remote",
        observed_status="FAILED",
        evidence={},
    )
    with pytest.raises(JobRepositoryError, match="Retry blocked"):
        env[2].request_retry(env[1], "HTTP_503")


def test_tampered_chain_detected(env):
    env[2].record_observation(
        env[1],
        provider="mock",
        provider_job_id="remote",
        observed_status="RUNNING",
        evidence={},
    )
    with env[0].connection() as db:
        db.execute(
            "UPDATE provider_reconciliation_evidence SET observed_status='SUCCEEDED'"
        )
    assert not env[2].inspect_job(env[1])["evidence_chain_valid"]


def test_expired_lease_flagged_without_requeue(env):
    repo, j, bridge = env
    repo.transition(j, "QUEUED")
    claim = WorkerLeaseManager(repo).claim_next("w")
    with repo.connection() as db:
        db.execute(
            "UPDATE render_job_leases SET expires_at=? WHERE job_id=?",
            ((datetime.now(UTC) - timedelta(seconds=1)).isoformat(), j),
        )
    assert bridge.inspect_job(j)["expired_lease"]
    assert bridge.flag_expired(j)
    assert repo.get_job(j)["status"] == "SUBMITTING"


def test_reopen_keeps_evidence(env):
    env[2].record_observation(
        env[1],
        provider="mock",
        provider_job_id="remote",
        observed_status="RUNNING",
        evidence={},
    )
    assert (
        ReconciliationIntegration(RenderJobRepository(env[0].database)).inspect_job(
            env[1]
        )["evidence_count"]
        == 1
    )
