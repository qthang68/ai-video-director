import pytest

from orchestration.render_cost_guard import CostGuardError, RenderCostGuard
from orchestration.render_job_repository import RenderJobRepository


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
    return repo, guard, job


def state(env):
    with env[0].connection() as db:
        return db.execute(
            "SELECT state FROM cost_reservations WHERE job_id=?", (env[2],)
        ).fetchone()["state"]


def test_direct_settle_blocked(env):
    with pytest.raises(CostGuardError):
        env[1].settle(env[2], "0.50")


def test_direct_release_blocked(env):
    with pytest.raises(CostGuardError):
        env[1].release(env[2])


def test_settle_does_not_mutate(env):
    with pytest.raises(CostGuardError):
        env[1].settle(env[2], "0.50")
    assert state(env) == "RESERVED"


def test_release_does_not_mutate(env):
    with pytest.raises(CostGuardError):
        env[1].release(env[2])
    assert state(env) == "RESERVED"


def test_reservation_still_supported(env):
    assert state(env) == "RESERVED"


def test_reopen_still_blocked(env):
    other = RenderCostGuard(RenderJobRepository(env[0].database))
    with pytest.raises(CostGuardError):
        other.release(env[2])


def test_no_completed_side_effect(env):
    before = env[0].get_job(env[2])["status"]
    with pytest.raises(CostGuardError):
        env[1].settle(env[2], "0.00")
    assert env[0].get_job(env[2])["status"] == before


def test_no_audit_forgery(env):
    with pytest.raises(CostGuardError):
        env[1].release(env[2])
    assert state(env) == "RESERVED"
