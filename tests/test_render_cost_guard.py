import pytest

from orchestration.render_cost_guard import CostGuardError, RenderCostGuard, money
from orchestration.render_job_repository import RenderJobRepository


@pytest.fixture
def env(tmp_path):
    repo = RenderJobRepository(tmp_path / "jobs.sqlite3")
    guard = RenderCostGuard(repo)
    guard.set_limits(
        "p", project_budget="10.00", daily_budget="5.00", per_job_budget="3.00"
    )
    return repo, guard


def job(env, scene):
    return env[0].create_job(
        project_id="p",
        scene_id=scene,
        provider="mock",
        model="test",
        request={"scene": scene},
    )["job_id"]


def test_reserve(env):
    assert env[1].reserve(job(env, "a"), "2.00", confirmed=True)["state"] == "RESERVED"


def test_confirmation_required(env):
    with pytest.raises(CostGuardError):
        env[1].reserve(job(env, "a"), "1.00")


def test_per_job_limit(env):
    with pytest.raises(CostGuardError):
        env[1].reserve(job(env, "a"), "3.01", confirmed=True)


def test_daily_limit(env):
    env[1].reserve(job(env, "a"), "3.00", confirmed=True)
    with pytest.raises(CostGuardError):
        env[1].reserve(job(env, "b"), "2.01", confirmed=True)


def test_project_limit_across_days(env):
    for i in range(3):
        env[1].reserve(
            job(env, str(i)), "3.00", confirmed=True, utc_day=f"2026-12-{i + 1:02d}"
        )
    with pytest.raises(CostGuardError):
        env[1].reserve(job(env, "last"), "2.00", confirmed=True, utc_day="2026-12-04")


def test_idempotent_reservation(env):
    j = job(env, "a")
    assert env[1].reserve(j, "1.00", confirmed=True) == env[1].reserve(
        j, "1.00", confirmed=True
    )


def test_settlement(env):
    j = job(env, "a")
    env[1].reserve(j, "2.00", confirmed=True)

    with pytest.raises(CostGuardError):
        env[1].settle(j, "1.50")

    with env[0].connection() as db:
        row = db.execute(
            "SELECT state, actual FROM cost_reservations WHERE job_id=?",
            (j,),
        ).fetchone()

    assert row["state"] == "RESERVED"
    assert row["actual"] is None


def test_overrun_rejected(env):
    j = job(env, "a")
    env[1].reserve(j, "1.00", confirmed=True)
    with pytest.raises(CostGuardError):
        env[1].settle(j, "1.01")


def test_release_frees_budget(env):
    j = job(env, "a")
    env[1].reserve(j, "3.00", confirmed=True)

    with pytest.raises(CostGuardError):
        env[1].release(j)

    with env[0].connection() as db:
        row = db.execute(
            "SELECT state FROM cost_reservations WHERE job_id=?",
            (j,),
        ).fetchone()

    assert row["state"] == "RESERVED"

def test_float_rejected():
    with pytest.raises(CostGuardError):
        money(1.5)


def test_negative_rejected():
    with pytest.raises(CostGuardError):
        money("-1.00")


def test_missing_limits(tmp_path):
    repo = RenderJobRepository(tmp_path / "x.sqlite3")
    g = RenderCostGuard(repo)
    j = repo.create_job(
        project_id="unknown", scene_id="s", provider="mock", model="test", request={}
    )["job_id"]
    with pytest.raises(CostGuardError):
        g.reserve(j, "1.00", confirmed=True)
