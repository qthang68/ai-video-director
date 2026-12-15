"""Windows-safe SQLite multi-process integration tests, no network/provider calls."""

import concurrent.futures
import multiprocessing as mp
import sqlite3

import pytest

from orchestration.render_atomic_claim import AtomicReservedClaim
from orchestration.render_attempt_repository import RenderAttemptRepository
from orchestration.render_cost_guard import RenderCostGuard
from orchestration.render_job_queue import RenderJobQueue
from orchestration.render_job_repository import JobRepositoryError, RenderJobRepository


def worker_claim(db):
    return AtomicReservedClaim(RenderJobRepository(db)).claim_next("process-worker")


def worker_reserve(args):
    db, job_id = args
    try:
        RenderCostGuard(RenderJobRepository(db)).reserve(job_id, "1.00", confirmed=True)
        return True
    except JobRepositoryError:
        return False


def worker_attempt(args):
    db, job_id = args
    try:
        return RenderAttemptRepository(RenderJobRepository(db)).create(job_id)
    except JobRepositoryError:
        return None


@pytest.fixture
def env(tmp_path):
    db = tmp_path / "jobs.sqlite3"
    repo = RenderJobRepository(db)
    cost = RenderCostGuard(repo)
    cost.set_limits(
        "p", project_budget="3.00", daily_budget="3.00", per_job_budget="1.00"
    )
    return db, repo, cost


def create(env, n, reserve=False):
    db, repo, cost = env
    ids = []
    for i in range(n):
        job = repo.create_job(
            project_id="p",
            scene_id=f"s{i}",
            provider="mock",
            model="test",
            request={"scene": i},
        )
        RenderJobQueue(repo).enqueue(job["job_id"])
        if reserve:
            cost.reserve(job["job_id"], "1.00", confirmed=True)
        ids.append(job["job_id"])
    return ids


def parallel(fn, items):
    with concurrent.futures.ProcessPoolExecutor(
        max_workers=4, mp_context=mp.get_context("spawn")
    ) as pool:
        return list(pool.map(fn, items))


def test_four_processes_claim_distinct_jobs(env):
    create(env, 3, reserve=True)
    results = parallel(worker_claim, [str(env[0])] * 4)
    claimed = [x["job_id"] for x in results if x]
    assert len(claimed) == 3 and len(set(claimed)) == 3


def test_parallel_reservations_respect_budget(env):
    ids = create(env, 5)
    results = parallel(worker_reserve, [(str(env[0]), j) for j in ids])
    assert sum(results) == 3
    with env[1].connection() as db:
        assert (
            db.execute(
                "SELECT COUNT(*) FROM cost_reservations WHERE state='RESERVED'"
            ).fetchone()[0]
            == 3
        )


def test_parallel_attempt_creation_single_active(env):
    j = create(env, 1)[0]
    results = parallel(worker_attempt, [(str(env[0]), j)] * 4)
    assert sum(x is not None for x in results) == 1


def test_no_claim_without_reservation(env):
    create(env, 2)
    assert all(x is None for x in parallel(worker_claim, [str(env[0])] * 4))


def test_sqlite_integrity_after_multiprocess_writes(env):
    create(env, 3, reserve=True)
    parallel(worker_claim, [str(env[0])] * 4)
    with sqlite3.connect(env[0]) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
