import pytest

from orchestration.render_atomic_claim import AtomicReservedClaim
from orchestration.render_cost_guard import RenderCostGuard
from orchestration.render_job_queue import RenderJobQueue
from orchestration.render_job_repository import RenderJobRepository


@pytest.fixture
def env(tmp_path):
    repo = RenderJobRepository(tmp_path / "jobs.sqlite3")
    cost = RenderCostGuard(repo)
    cost.set_limits(
        "p", project_budget="10.00", daily_budget="10.00", per_job_budget="3.00"
    )
    return repo, RenderJobQueue(repo), cost, AtomicReservedClaim(repo)


def add(env, scene, reserved=False):
    repo, queue, cost, _ = env
    j = repo.create_job(
        project_id="p",
        scene_id=scene,
        provider="mock",
        model="test",
        request={"scene": scene},
    )
    queue.enqueue(j["job_id"])
    if reserved:
        cost.reserve(j["job_id"], "1.00", confirmed=True)
    return j["job_id"]


def test_unreserved_skipped(env):
    j = add(env, "a")
    assert env[3].claim_next("w") is None
    assert env[0].get_job(j)["status"] == "QUEUED"


def test_reserved_claim(env):
    j = add(env, "a", True)
    c = env[3].claim_next("w")
    assert c["job_id"] == j and env[0].get_job(j)["status"] == "SUBMITTING"


def test_skips_unreserved_priority(env):
    add(env, "a")
    b = add(env, "b", True)
    assert env[3].claim_next("w")["job_id"] == b


def test_double_claim_prevented(env):
    add(env, "a", True)
    env[3].claim_next("w1")
    assert env[3].claim_next("w2") is None


def test_atomic_event(env):
    j = add(env, "a", True)
    env[3].claim_next("w")
    assert [x["new_status"] for x in env[0].events(j)] == [
        "PENDING",
        "QUEUED",
        "SUBMITTING",
    ]


def test_no_provider_calls_or_outputs(env):
    add(env, "a", True)
    env[3].claim_next("w")
    assert not list(env[0].database.parent.glob("*.mp4"))
