import pytest

from orchestration.render_attempt_repository import RenderAttemptRepository
from orchestration.render_cost_authorization import CostAuthorization
from orchestration.render_cost_guard import RenderCostGuard
from orchestration.render_job_repository import JobRepositoryError, RenderJobRepository


@pytest.fixture
def env(tmp_path):
    repo = RenderJobRepository(tmp_path / "jobs.sqlite3")
    job = repo.create_job(
        project_id="p", scene_id="s", provider="mock", model="test", request={}
    )["job_id"]
    cost = RenderCostGuard(repo)
    cost.set_limits(
        "p", project_budget="5.00", daily_budget="5.00", per_job_budget="2.00"
    )
    cost.reserve(job, "1.00", confirmed=True)
    attempt = RenderAttemptRepository(repo).create(job)
    return repo, job, attempt, CostAuthorization(repo)


def test_settlement_denied_without_billing_evidence(env):
    assert not env[3].evaluate(env[1], "SETTLE", attempt_id=env[2], actual_cost="0.50")[
        "authorized"
    ]


def test_release_denied_for_unknown_remote_outcome(env):
    assert not env[3].evaluate(env[1], "RELEASE", attempt_id=env[2])["authorized"]


def test_reservation_preserved(env):
    env[3].evaluate(env[1], "RELEASE", attempt_id=env[2])
    with env[0].connection() as db:
        assert (
            db.execute(
                "SELECT state FROM cost_reservations WHERE job_id=?", (env[1],)
            ).fetchone()["state"]
            == "RESERVED"
        )


def test_attempt_mismatch_denied(env):
    assert not env[3].evaluate(
        env[1], "SETTLE", attempt_id="other", actual_cost="0.50"
    )["authorized"]


def test_invalid_action_rejected(env):
    with pytest.raises(JobRepositoryError):
        env[3].evaluate(env[1], "REFUND")


def test_audit_persists(env):
    env[3].evaluate(env[1], "RELEASE", attempt_id=env[2])
    assert (
        len(CostAuthorization(RenderJobRepository(env[0].database)).audit(env[1])) == 1
    )


def test_no_actual_cost_rejected(env):
    with pytest.raises(JobRepositoryError):
        env[3].evaluate(env[1], "SETTLE", attempt_id=env[2])


def test_denial_never_changes_job(env):
    before = env[0].get_job(env[1])["status"]
    env[3].evaluate(env[1], "RELEASE", attempt_id=env[2])
    assert env[0].get_job(env[1])["status"] == before
