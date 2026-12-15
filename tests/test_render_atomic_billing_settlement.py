import pytest

from orchestration.render_atomic_billing_settlement import AtomicMockBillingSettlement
from orchestration.render_attempt_repository import RenderAttemptRepository
from orchestration.render_cost_guard import CostGuardError, RenderCostGuard
from orchestration.render_job_repository import JobRepositoryError, RenderJobRepository
from orchestration.render_trusted_billing_adapter import MockTrustedBillingAdapter


@pytest.fixture
def env(tmp_path):
    repo = RenderJobRepository(tmp_path / "jobs.sqlite3")
    jid = repo.create_job(
        project_id="p", scene_id="s", provider="mock", model="test", request={}
    )["job_id"]
    guard = RenderCostGuard(repo)
    guard.set_limits(
        "p", project_budget="5.00", daily_budget="5.00", per_job_budget="2.00"
    )
    guard.reserve(jid, "1.00", confirmed=True)
    aid = RenderAttemptRepository(repo).create(jid)
    RenderAttemptRepository(repo).bind_remote(aid, "mock-remote")
    return repo, jid, aid, guard, AtomicMockBillingSettlement(repo)


def receipt(env, amount="0.50", remote="mock-remote"):
    return MockTrustedBillingAdapter().receipt(env[2], remote, amount)


def test_mock_settlement_succeeds(env):
    assert env[4].settle(env[1], receipt(env))["settled"]


def test_actual_cost_recorded(env):
    env[4].settle(env[1], receipt(env))
    with env[0].connection() as db:
        row = db.execute(
            "SELECT state,actual FROM cost_reservations WHERE job_id=?", (env[1],)
        ).fetchone()
        assert (row["state"], row["actual"]) == ("SETTLED", "0.50")


def test_duplicate_settlement_rejected(env):
    env[4].settle(env[1], receipt(env))
    with pytest.raises(JobRepositoryError):
        env[4].settle(env[1], receipt(env))


def test_remote_mismatch_rejected(env):
    with pytest.raises(JobRepositoryError):
        env[4].settle(env[1], receipt(env, remote="other"))


def test_overrun_rejected(env):
    with pytest.raises(JobRepositoryError):
        env[4].settle(env[1], receipt(env, "2.00"))


def test_audit_atomic(env):
    env[4].settle(env[1], receipt(env))
    with env[0].connection() as db:
        assert (
            db.execute("SELECT COUNT(*) FROM mock_settlement_audit").fetchone()[0] == 1
        )


def test_direct_settle_still_blocked(env):
    with pytest.raises(CostGuardError):
        env[3].settle(env[1], "0.50")


def test_nonmock_provider_not_allowed(env):
    with env[0].connection() as db:
        db.execute("UPDATE render_jobs SET provider='paid' WHERE job_id=?", (env[1],))
    with pytest.raises(JobRepositoryError):
        env[4].settle(env[1], receipt(env))
