"""Concurrent checkpoint crash recovery tests. Windows spawn compatible."""

from __future__ import annotations

import concurrent.futures
import multiprocessing as mp
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from orchestration.render_billing_immutable_ledger import ImmutableBillingLedger
from orchestration.render_checkpoint_monotonic import MonotonicCheckpoint
from orchestration.render_checkpoint_reconciliation import CheckpointReconciliation
from orchestration.render_cost_guard import RenderCostGuard
from orchestration.render_job_repository import RenderJobRepository

CHILD = """import os,sys
from orchestration.render_job_repository import RenderJobRepository
from orchestration.render_checkpoint_monotonic import MonotonicCheckpoint
class CrashCheckpoint(MonotonicCheckpoint):
    def _crash_hook(self, point):
        if point == sys.argv[3]:
            os._exit(93)
repo = RenderJobRepository(sys.argv[1])
CrashCheckpoint(repo, sys.argv[2]).update()
"""


def worker_update(args):
    database, checkpoint_path = args
    return MonotonicCheckpoint(RenderJobRepository(database), checkpoint_path).update()


def run_parallel(args):
    with concurrent.futures.ProcessPoolExecutor(
        max_workers=3, mp_context=mp.get_context("spawn")
    ) as pool:
        return list(pool.map(worker_update, args))


@pytest.fixture
def env(tmp_path):
    database = tmp_path / "jobs.sqlite3"
    repo = RenderJobRepository(database)
    ledger = ImmutableBillingLedger(repo)
    ledger.append("event-001", "TEST", {"value": 1})
    checkpoint_path = tmp_path / "checkpoint.json"
    MonotonicCheckpoint(repo, checkpoint_path).update()
    ledger.append("event-002", "TEST", {"value": 2})
    guard = RenderCostGuard(repo)
    guard.set_limits(
        "p", project_budget="5.00", daily_budget="5.00", per_job_budget="2.00"
    )
    job = repo.create_job(
        project_id="p", scene_id="s", provider="mock", model="test", request={}
    )
    guard.reserve(job["job_id"], "1.00", confirmed=True)
    return database, checkpoint_path, job["job_id"]


def crash(env, point):
    root = Path(__file__).resolve().parents[1]
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(None, [str(root), environment.get("PYTHONPATH")])
    )
    result = subprocess.run(
        [sys.executable, "-c", CHILD, str(env[0]), str(env[1]), point],
        cwd=root,
        env=environment,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 93, (
        f"Expected exit 93, got {result.returncode}\n{result.stderr}"
    )


def inspect(env):
    return CheckpointReconciliation(RenderJobRepository(env[0]), env[1]).inspect()


def reservation(env):
    with RenderJobRepository(env[0]).connection() as db:
        return dict(
            db.execute(
                "SELECT state, reserved, actual FROM cost_reservations WHERE job_id=?",
                (env[2],),
            ).fetchone()
        )


def test_crash_before_replace_preserves_old(env):
    crash(env, "BEFORE_REPLACE")
    assert (
        MonotonicCheckpoint(RenderJobRepository(env[0]), env[1])._load()["sequence"]
        == 1
    )


def test_crash_after_replace_preserves_new(env):
    crash(env, "AFTER_REPLACE")
    assert (
        MonotonicCheckpoint(RenderJobRepository(env[0]), env[1])._load()["sequence"]
        == 2
    )


def test_reconciliation_detects_ahead_state(env):
    crash(env, "AFTER_REPLACE")
    report = inspect(env)
    assert report["status"] == "CHECKPOINT_AHEAD_OF_STATE"
    assert report["safe_to_settle"] is False


def test_three_workers_recover_after_crash(env):
    crash(env, "BEFORE_REPLACE")
    results = run_parallel([(str(env[0]), str(env[1]))] * 3)
    assert len(results) == 3
    assert all(result["sequence"] == 2 for result in results)
    assert inspect(env)["status"] == "CONSISTENT"


def test_monotonic_sequence_never_decreases(env):
    crash(env, "BEFORE_REPLACE")
    run_parallel([(str(env[0]), str(env[1]))] * 3)
    assert (
        MonotonicCheckpoint(RenderJobRepository(env[0]), env[1])._load()["sequence"]
        == 2
    )


def test_hash_chain_integrity_after_crash(env):
    crash(env, "BEFORE_REPLACE")
    repo = RenderJobRepository(env[0])
    assert ImmutableBillingLedger(repo).verify_chain()
    with sqlite3.connect(env[0]) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_cost_reservation_unchanged(env):
    before = reservation(env)
    crash(env, "BEFORE_REPLACE")
    run_parallel([(str(env[0]), str(env[1]))] * 3)
    after = reservation(env)
    assert before == after
    assert after["state"] == "RESERVED"
    assert after["actual"] is None


def test_restart_reconciliation_consistent(env):
    crash(env, "BEFORE_REPLACE")
    run_parallel([(str(env[0]), str(env[1]))] * 3)
    report = CheckpointReconciliation(RenderJobRepository(env[0]), env[1]).inspect()
    assert report["status"] == "CONSISTENT"
    assert report["safe_to_settle"] is False
