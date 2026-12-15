"""Multi-process settlement and recovery safeguards; temporary SQLite only."""

import concurrent.futures
import multiprocessing as mp
from datetime import UTC, datetime, timedelta

import pytest

from orchestration.render_cost_guard import CostGuardError, RenderCostGuard
from orchestration.render_job_repository import JobRepositoryError, RenderJobRepository
from orchestration.render_retry_authorization import VerifiedRetryAuthorization
from orchestration.render_worker_fencing import WorkerFencing
from orchestration.render_worker_lease import WorkerLeaseManager


def settle_worker(args):
    path, jid = args
    try:
        RenderCostGuard(RenderJobRepository(path)).settle(jid, "0.75")
        return True
    except CostGuardError:
        return False


def release_worker(args):
    path, jid = args
    try:
        RenderCostGuard(RenderJobRepository(path)).release(jid)
        return True
    except CostGuardError:
        return False


def run_parallel(fn, inputs):
    with concurrent.futures.ProcessPoolExecutor(
        max_workers=4, mp_context=mp.get_context("spawn")
    ) as pool:
        return list(pool.map(fn, inputs))


@pytest.fixture
def env(tmp_path):
    path = tmp_path / "cost.sqlite3"
    repo = RenderJobRepository(path)
    cost = RenderCostGuard(repo)
    cost.set_limits(
        "p", project_budget="3.00", daily_budget="3.00", per_job_budget="2.00"
    )
    job = repo.create_job(
        project_id="p", scene_id="s", provider="mock", model="test", request={}
    )
    cost.reserve(job["job_id"], "1.00", confirmed=True)
    return path, repo, job["job_id"]


def test_concurrent_settlement_only_once(env):
    path, repo, jid = env

    results = run_parallel(
        settle_worker,
        [(str(path), jid)] * 4,
    )

    assert sum(results) == 0

    with repo.connection() as db:
        row = db.execute(
            "SELECT state FROM cost_reservations WHERE job_id=?",
            (jid,),
        ).fetchone()

    assert row["state"] == "RESERVED"


def test_concurrent_release_only_once(env):
    path, repo, jid = env

    results = run_parallel(
        release_worker,
        [(str(path), jid)] * 4,
    )

    assert sum(results) == 0

    with repo.connection() as db:
        row = db.execute(
            "SELECT state FROM cost_reservations WHERE job_id=?",
            (jid,),
        ).fetchone()

    assert row["state"] == "RESERVED"


def test_unknown_outcome_keeps_reservation(env):
    _, repo, jid = env
    repo.transition(jid, "QUEUED")
    WorkerLeaseManager(repo).claim_next("worker")
    with repo.connection() as db:
        db.execute(
            "UPDATE render_job_leases SET expires_at=? WHERE job_id=?",
            ((datetime.now(UTC) - timedelta(seconds=1)).isoformat(), jid),
        )
    assert WorkerFencing(repo).inspect_crashed()[0]["safe_to_resubmit"] is False
    with repo.connection() as db:
        assert (
            db.execute(
                "SELECT state FROM cost_reservations WHERE job_id=?", (jid,)
            ).fetchone()["state"]
            == "RESERVED"
        )


def test_retry_denied_even_with_reservation(env):
    _, repo, jid = env
    assert VerifiedRetryAuthorization(repo).evaluate(jid)["authorized"] is False
    with repo.connection() as db:
        assert (
            db.execute(
                "SELECT state FROM cost_reservations WHERE job_id=?", (jid,)
            ).fetchone()["state"]
            == "RESERVED"
        )


def test_completed_job_rejects_stale_worker(env):
    _, repo, jid = env
    repo.transition(jid, "QUEUED")
    claim = WorkerLeaseManager(repo).claim_next("worker")
    for state in ("RUNNING", "DOWNLOADING", "VALIDATING", "COMPLETED"):
        repo.transition(jid, state)
    with pytest.raises(JobRepositoryError):
        WorkerFencing(repo).transition(jid, claim["lease_token"], "RUNNING")
    assert repo.get_job(jid)["status"] == "COMPLETED"
