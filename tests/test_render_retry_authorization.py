import pytest

from orchestration.render_cost_guard import RenderCostGuard
from orchestration.render_job_repository import JobRepositoryError, RenderJobRepository
from orchestration.render_provider_reconciliation import ProviderReconciliation
from orchestration.render_retry_authorization import VerifiedRetryAuthorization


@pytest.fixture
def env(tmp_path):
    repo = RenderJobRepository(tmp_path / "jobs.sqlite3")
    job = repo.create_job(
        project_id="p", scene_id="s", provider="mock", model="test", request={}
    )["job_id"]
    return repo, job, VerifiedRetryAuthorization(repo)


def test_no_evidence_denied(env):
    assert env[2].evaluate(env[1])["authorized"] is False


def test_denial_audited(env):
    env[2].evaluate(env[1])
    assert env[2].audit(env[1])[0]["decision"] == "DENIED"


def test_not_found_denied(env):
    ProviderReconciliation(env[0]).record(
        env[1],
        provider="mock",
        provider_job_id="remote",
        observed_status="NOT_FOUND",
        evidence={},
    )
    assert not env[2].evaluate(env[1])["authorized"]


def test_failed_observation_still_denied(env):
    ProviderReconciliation(env[0]).record(
        env[1],
        provider="mock",
        provider_job_id="remote",
        observed_status="FAILED",
        evidence={},
    )
    assert "authenticated" in env[2].evaluate(env[1])["reason"]


def test_reservation_does_not_bypass_denial(env):
    cost = RenderCostGuard(env[0])
    cost.set_limits(
        "p", project_budget="5.00", daily_budget="5.00", per_job_budget="2.00"
    )
    cost.reserve(env[1], "1.00", confirmed=True)
    assert not env[2].evaluate(env[1])["authorized"]


def test_job_state_unchanged(env):
    before = env[0].get_job(env[1])["status"]
    env[2].evaluate(env[1])
    assert env[0].get_job(env[1])["status"] == before


def test_unknown_job_rejected(env):
    with pytest.raises(JobRepositoryError):
        env[2].evaluate("missing")


def test_reopen_persists_audit(env):
    env[2].evaluate(env[1])
    other = VerifiedRetryAuthorization(RenderJobRepository(env[0].database))
    assert len(other.audit(env[1])) == 1
