"""E2E crash hardening: isolated SQLite, mock remote ID, no paid provider."""

from datetime import UTC, datetime, timedelta

import pytest

from orchestration.render_atomic_claim import AtomicReservedClaim
from orchestration.render_attempt_recovery import AttemptRecovery
from orchestration.render_attempt_repository import RenderAttemptRepository
from orchestration.render_cost_guard import RenderCostGuard
from orchestration.render_job_queue import RenderJobQueue
from orchestration.render_job_repository import JobRepositoryError, RenderJobRepository
from orchestration.render_provider_status import (
    MockStatusAdapter,
    ProviderStatusService,
)
from orchestration.render_retry_authorization import VerifiedRetryAuthorization
from orchestration.render_worker_fencing import WorkerFencing


@pytest.fixture
def crashed(tmp_path):
    path = tmp_path / "e2e.sqlite3"
    repo = RenderJobRepository(path)
    job = repo.create_job(
        project_id="p",
        scene_id="s",
        provider="mock",
        model="test",
        request={"prompt": "scene"},
    )
    queue = RenderJobQueue(repo)
    queue.enqueue(job["job_id"])
    cost = RenderCostGuard(repo)
    cost.set_limits(
        "p", project_budget="10.00", daily_budget="10.00", per_job_budget="2.00"
    )
    cost.reserve(job["job_id"], "1.00", confirmed=True)
    claim = AtomicReservedClaim(repo).claim_next("worker")
    attempts = RenderAttemptRepository(repo)
    aid = attempts.create(job["job_id"])
    attempts.bind_remote(aid, "remote-123")
    ProviderStatusService(repo, MockStatusAdapter({"remote-123": "RUNNING"})).observe(
        aid
    )
    with repo.connection() as db:
        db.execute(
            "UPDATE render_job_leases SET expires_at=? WHERE job_id=?",
            ((datetime.now(UTC) - timedelta(seconds=1)).isoformat(), job["job_id"]),
        )
    return path, job["job_id"], aid, claim


def test_reopen_preserves_job_and_attempt(crashed):
    path, j, aid, _ = crashed
    repo = RenderJobRepository(path)
    assert repo.get_job(j)["status"] == "SUBMITTING"
    assert RenderAttemptRepository(repo).get(aid)["job_id"] == j


def test_remote_id_survives_reopen(crashed):
    path, _, aid, _ = crashed
    assert (
        RenderAttemptRepository(RenderJobRepository(path)).get(aid)["provider_job_id"]
        == "remote-123"
    )


def test_budget_not_released_after_crash(crashed):
    path, j, _, _ = crashed
    repo = RenderJobRepository(path)
    with repo.connection() as db:
        row = db.execute(
            "SELECT state,reserved FROM cost_reservations WHERE job_id=?", (j,)
        ).fetchone()
    assert row["state"] == "RESERVED" and row["reserved"] == "1.00"


def test_expired_worker_cannot_write(crashed):
    path, j, _, claim = crashed
    with pytest.raises(JobRepositoryError):
        WorkerFencing(RenderJobRepository(path)).transition(
            j, claim["lease_token"], "RUNNING"
        )


def test_recovery_never_requeues(crashed):
    path, j, aid, _ = crashed
    repo = RenderJobRepository(path)
    report = AttemptRecovery(repo).audit_review(aid)
    assert report["safe_to_resubmit"] is False
    assert repo.get_job(j)["status"] == "SUBMITTING"


def test_mock_evidence_cannot_authorize_retry(crashed):
    path, j, _, _ = crashed
    assert (
        VerifiedRetryAuthorization(RenderJobRepository(path)).evaluate(j)["authorized"]
        is False
    )


def test_no_duplicate_job_on_reopen(crashed):
    path, j, _, _ = crashed
    repo = RenderJobRepository(path)
    again = repo.create_job(
        project_id="p",
        scene_id="s",
        provider="mock",
        model="test",
        request={"prompt": "scene"},
    )
    assert again["job_id"] == j


def test_no_second_active_attempt(crashed):
    path, j, _, _ = crashed
    with pytest.raises(JobRepositoryError):
        RenderAttemptRepository(RenderJobRepository(path)).create(j)
