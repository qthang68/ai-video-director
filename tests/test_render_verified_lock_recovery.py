"""Verified SQLite contention and checkpoint recovery, Windows-compatible."""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

from orchestration.render_billing_immutable_ledger import ImmutableBillingLedger
from orchestration.render_checkpoint_monotonic import MonotonicCheckpoint
from orchestration.render_checkpoint_reconciliation import CheckpointReconciliation
from orchestration.render_cost_guard import RenderCostGuard
from orchestration.render_job_repository import RenderJobRepository

HOLDER = """import sqlite3,sys,time
from pathlib import Path
c=sqlite3.connect(sys.argv[1],isolation_level=None,timeout=10)
c.execute('BEGIN IMMEDIATE')
c.execute("INSERT INTO lock_probe VALUES ('uncommitted')")
Path(sys.argv[2]).write_text('held')
while True: time.sleep(1)
"""
WRITER = """import sqlite3,sys
from pathlib import Path
from orchestration.render_job_repository import RenderJobRepository
from orchestration.render_checkpoint_monotonic import MonotonicCheckpoint
c=sqlite3.connect(sys.argv[1],timeout=20,isolation_level=None)
Path(sys.argv[3]).write_text('about-to-request')
c.execute('BEGIN IMMEDIATE')
c.execute('INSERT INTO lock_probe VALUES (?)',(sys.argv[4],))
c.execute('COMMIT')
c.close()
MonotonicCheckpoint(RenderJobRepository(sys.argv[1]),sys.argv[2]).update()
"""


@pytest.fixture
def env(tmp_path):
    path = tmp_path / "jobs.sqlite3"
    repo = RenderJobRepository(path)
    ledger = ImmutableBillingLedger(repo)
    ledger.append("a", "TEST", {"n": 1})
    cp = tmp_path / "checkpoint.json"
    MonotonicCheckpoint(repo, cp).update()
    ledger.append("b", "TEST", {"n": 2})
    with repo.connection() as db:
        db.execute("CREATE TABLE lock_probe (value TEXT PRIMARY KEY)")
    cost = RenderCostGuard(repo)
    cost.set_limits(
        "p", project_budget="5.00", daily_budget="5.00", per_job_budget="2.00"
    )
    job = repo.create_job(
        project_id="p", scene_id="s", provider="mock", model="test", request={}
    )["job_id"]
    cost.reserve(job, "1.00", confirmed=True)
    return path, cp, job, tmp_path


def wait_file(path):
    deadline = time.monotonic() + 15
    while not path.exists() and time.monotonic() < deadline:
        time.sleep(0.025)
    assert path.exists(), f"No signal: {path}"


def exercise(env):
    path, cp, job, root = env
    e = os.environ.copy()
    e["PYTHONPATH"] = os.pathsep.join(
        filter(None, [str(Path(__file__).resolve().parents[1]), e.get("PYTHONPATH")])
    )
    holder = subprocess.Popen(
        [sys.executable, "-c", HOLDER, str(path), str(root / "held")],
        env=e,
        stderr=subprocess.PIPE,
    )
    writers = []
    try:
        wait_file(root / "held")
        for i in range(3):
            p = subprocess.Popen(
                [
                    sys.executable,
                    "-c",
                    WRITER,
                    str(path),
                    str(cp),
                    str(root / f"w{i}"),
                    f"w{i}",
                ],
                env=e,
                stderr=subprocess.PIPE,
            )
            writers.append(p)
        for i in range(3):
            wait_file(root / f"w{i}")
        # Independent SQLite probe confirms the holder is blocking writes.
        with sqlite3.connect(path, timeout=0.1, isolation_level=None) as probe:
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                probe.execute("BEGIN IMMEDIATE")
        assert all(p.poll() is None for p in writers)
        holder.kill()
        holder.communicate(timeout=5)
        codes = []
        for p in writers:
            _, err = p.communicate(timeout=35)
            codes.append((p.returncode, err.decode(errors="replace")))
        return codes
    finally:
        for p in [holder, *writers]:
            if p.poll() is None:
                p.kill()
            try:
                p.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
                p.communicate()


def test_lock_proven_and_writers_finish(env):
    assert all(code == 0 for code, _ in exercise(env))


def test_uncommitted_rollback(env):
    exercise(env)
    with sqlite3.connect(env[0]) as db:
        assert (
            db.execute(
                "SELECT COUNT(*) FROM lock_probe WHERE value='uncommitted'"
            ).fetchone()[0]
            == 0
        )


def test_all_writers_commit(env):
    exercise(env)
    with sqlite3.connect(env[0]) as db:
        assert db.execute("SELECT COUNT(*) FROM lock_probe").fetchone()[0] == 3


def test_checkpoint_reconciles(env):
    exercise(env)
    assert (
        CheckpointReconciliation(RenderJobRepository(env[0]), env[1]).inspect()[
            "status"
        ]
        == "CONSISTENT"
    )


def test_hash_chain_valid(env):
    exercise(env)
    assert ImmutableBillingLedger(RenderJobRepository(env[0])).verify_chain()


def test_sqlite_integrity(env):
    exercise(env)
    with sqlite3.connect(env[0]) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_cost_unchanged(env):
    exercise(env)
    with RenderJobRepository(env[0]).connection() as db:
        r = db.execute(
            "SELECT state,reserved,actual FROM cost_reservations WHERE job_id=?",
            (env[2],),
        ).fetchone()
        assert (r["state"], r["reserved"], r["actual"]) == ("RESERVED", "1.00", None)


def test_restart_fail_closed(env):
    exercise(env)
    report = CheckpointReconciliation(RenderJobRepository(env[0]), env[1]).inspect()
    assert report["safe_to_settle"] is False
