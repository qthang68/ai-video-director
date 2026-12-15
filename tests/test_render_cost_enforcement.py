import pytest

from orchestration.render_attempt_repository import RenderAttemptRepository
from orchestration.render_billing_evidence import BillingEvidence
from orchestration.render_cost_enforcement import CostEnforcement
from orchestration.render_cost_guard import RenderCostGuard
from orchestration.render_job_repository import JobRepositoryError, RenderJobRepository


@pytest.fixture
def env(tmp_path):
    repo = RenderJobRepository(tmp_path / "jobs.sqlite3")
    job = repo.create_job(
        project_id="p", scene_id="s", provider="mock", model="test", request={}
    )["job_id"]
    guard = RenderCostGuard(repo)
    guard.set_limits(
        "p", project_budget="5.00", daily_budget="5.00", per_job_budget="2.00"
    )
    guard.reserve(job, "1.00", confirmed=True)
    attempt = RenderAttemptRepository(repo).create(job)
    return repo, job, attempt, CostEnforcement(repo)


def state(env):
    with env[0].connection() as db:
        return db.execute(
            "SELECT state FROM cost_reservations WHERE job_id=?", (env[1],)
        ).fetchone()["state"]


def test_mock_billing_is_untrusted(env):
    assert (
        BillingEvidence(env[0]).record_mock(env[2], "0.75", {"source": "mock"})[
            "authenticated"
        ]
        is False
    )


def test_settle_denied(env):
    with pytest.raises(JobRepositoryError, match="blocked"):
        env[3].settle(env[1], env[2], "0.75")


def test_release_denied(env):
    with pytest.raises(JobRepositoryError, match="blocked"):
        env[3].release(env[1], env[2])


def test_reservation_remains(env):
    with pytest.raises(JobRepositoryError):
        env[3].release(env[1], env[2])
    assert state(env) == "RESERVED"


def test_denial_audited(env):
    with pytest.raises(JobRepositoryError):
        env[3].settle(env[1], env[2], "0.75")
    assert env[3].authorization.audit(env[1])[0]["decision"] == "DENIED"


def test_invalid_amount_rejected(env):
    with pytest.raises(JobRepositoryError):
        env[3].settle(env[1], env[2], "-1.00")


def test_unknown_attempt_rejected(env):
    with pytest.raises(JobRepositoryError):
        BillingEvidence(env[0]).record_mock("unknown", "0.50", {})


def test_reopen_preserves_billing(env):
    BillingEvidence(env[0]).record_mock(env[2], "0.50", {})
    with RenderJobRepository(env[0].database).connection() as db:
        assert db.execute("SELECT COUNT(*) FROM billing_evidence_v3").fetchone()[0] == 1
