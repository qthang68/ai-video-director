"""Windows spawn-safe concurrency and crash checks for mock settlement."""

import concurrent.futures
import multiprocessing as mp
import sqlite3
import subprocess
import sys
import time

import pytest

from orchestration.render_atomic_billing_settlement import AtomicMockBillingSettlement
from orchestration.render_attempt_repository import RenderAttemptRepository
from orchestration.render_cost_guard import RenderCostGuard
from orchestration.render_job_repository import JobRepositoryError, RenderJobRepository
from orchestration.render_trusted_billing_adapter import MockTrustedBillingAdapter
from orchestration.render_worker_lease import WorkerLeaseManager


def settle_child(args):
    path, jid, aid = args
    try:
        repo = RenderJobRepository(path)
        receipt = MockTrustedBillingAdapter().receipt(aid, "remote-1", "0.50")
        return AtomicMockBillingSettlement(repo).settle(jid, receipt)["settled"]
    except JobRepositoryError:
        return False


@pytest.fixture
def env(tmp_path):
    path = tmp_path / "jobs.sqlite3"
    repo = RenderJobRepository(path)
    j = repo.create_job(
        project_id="p", scene_id="s", provider="mock", model="test", request={}
    )["job_id"]
    guard = RenderCostGuard(repo)
    guard.set_limits(
        "p", project_budget="5.00", daily_budget="5.00", per_job_budget="2.00"
    )
    guard.reserve(j, "1.00", confirmed=True)
    aid = RenderAttemptRepository(repo).create(j)
    RenderAttemptRepository(repo).bind_remote(aid, "remote-1")
    AtomicMockBillingSettlement(repo)
    return path, j, aid


def state(env):
    with sqlite3.connect(env[0]) as db:
        return db.execute(
            "SELECT state,actual FROM cost_reservations WHERE job_id=?", (env[1],)
        ).fetchone(), db.execute(
            "SELECT COUNT(*) FROM mock_settlement_audit"
        ).fetchone()[0]


def test_four_processes_one_settlement(env):
    with concurrent.futures.ProcessPoolExecutor(
        max_workers=4, mp_context=mp.get_context("spawn")
    ) as pool:
        assert sum(pool.map(settle_child, [(str(env[0]), env[1], env[2])] * 4)) == 1


def test_unique_audit_after_race(env):
    with concurrent.futures.ProcessPoolExecutor(
        max_workers=4, mp_context=mp.get_context("spawn")
    ) as pool:
        list(pool.map(settle_child, [(str(env[0]), env[1], env[2])] * 4))
    assert state(env)[1] == 1


def test_settled_and_audit_consistent(env):
    assert settle_child((str(env[0]), env[1], env[2]))
    assert state(env) == (("SETTLED", "0.50"), 1)


def test_lease_prevents_settlement(env):
    repo = RenderJobRepository(env[0])
    repo.transition(env[1], "QUEUED")
    WorkerLeaseManager(repo).claim_next("w")
    assert not settle_child((str(env[0]), env[1], env[2]))
    assert state(env)[0][0] == "RESERVED"


def test_nonmock_provider_rejected(env):
    with sqlite3.connect(env[0]) as db:
        db.execute("UPDATE render_jobs SET provider='paid' WHERE job_id=?", (env[1],))
    assert not settle_child((str(env[0]), env[1], env[2]))


def test_overrun_never_settles(env):
    repo = RenderJobRepository(env[0])
    receipt = MockTrustedBillingAdapter().receipt(env[2], "remote-1", "2.00")
    with pytest.raises(JobRepositoryError):
        AtomicMockBillingSettlement(repo).settle(env[1], receipt)
    assert state(env)[0][0] == "RESERVED"


CHILD = """import sqlite3,sys,time
from pathlib import Path
c=sqlite3.connect(sys.argv[1],isolation_level=None)
c.execute('BEGIN IMMEDIATE')
c.execute("UPDATE cost_reservations SET state='SETTLED',actual='0.50' WHERE job_id=?",(sys.argv[3],))
c.execute('INSERT INTO mock_settlement_audit VALUES (?,?,?,?)',(sys.argv[3],sys.argv[4],'0.50','test'))
if sys.argv[5]=='commit': c.execute('COMMIT')
Path(sys.argv[2]).write_text('ready')
while True:time.sleep(1)
"""


def crash(env, mode):
    ready = env[0].parent / (mode + ".ready")
    p = subprocess.Popen(
        [sys.executable, "-c", CHILD, str(env[0]), str(ready), env[1], env[2], mode],
        stderr=subprocess.PIPE,
    )
    try:
        deadline = time.monotonic() + 15
        while not ready.exists() and p.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert ready.exists(), f"Child exited: {p.poll()}"
    finally:
        if p.poll() is None:
            p.kill()
        p.communicate(timeout=5)


def test_crash_before_commit_rolls_back_both(env):
    crash(env, "open")
    assert state(env) == (("RESERVED", None), 0)


def test_crash_after_commit_preserves_both(env):
    crash(env, "commit")
    assert state(env) == (("SETTLED", "0.50"), 1)
