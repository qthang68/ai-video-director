import pytest

from orchestration.render_cost_guard import RenderCostGuard
from orchestration.render_job_queue import RenderJobQueue
from orchestration.render_job_repository import RenderJobRepository
from orchestration.render_provider import MockRenderProvider
from orchestration.render_worker import RenderWorker


@pytest.fixture
def env(tmp_path):
    repo = RenderJobRepository(tmp_path / "jobs.sqlite3")
    queue = RenderJobQueue(repo)
    cost = RenderCostGuard(repo)
    cost.set_limits(
        "p", project_budget="10.00", daily_budget="10.00", per_job_budget="2.00"
    )
    provider = MockRenderProvider()
    worker = RenderWorker(repo, provider)
    return repo, queue, cost, provider, worker


def job(env, scene="s1", reserve=False):
    repo, queue, cost, _, _ = env
    j = repo.create_job(
        project_id="p",
        scene_id=scene,
        provider="mock",
        model="test",
        request={"scene": scene},
    )
    queue.enqueue(j["job_id"])
    if reserve:
        cost.reserve(j["job_id"], "1.00", confirmed=True)
    return j["job_id"]


def test_no_reservation_no_provider_call(env):
    j = job(env)
    assert env[4].run_once("w") is None
    assert env[3].calls == 0 and env[0].get_job(j)["status"] == "QUEUED"


def test_reserved_mock_call(env):
    j = job(env, reserve=True)
    result = env[4].run_once("w")
    assert result["job_id"] == j and env[3].calls == 1


def test_mock_not_marked_completed(env):
    j = job(env, reserve=True)
    env[4].run_once("w")
    assert env[0].get_job(j)["status"] == "SUBMITTING"


def test_mock_failure_not_requeued(env):
    j = job(env, reserve=True)
    env[3].fail = True
    assert env[4].run_once("w")["needs_reconciliation"]
    assert env[0].get_job(j)["status"] == "SUBMITTING"


def test_second_run_no_duplicate(env):
    job(env, reserve=True)
    env[4].run_once("w")
    env[4].run_once("w")
    assert env[3].calls == 1


def test_empty_queue(env):
    assert env[4].run_once("w") is None
