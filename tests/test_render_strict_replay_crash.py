"""Eight Windows-compatible strict lock contention checks."""

import multiprocessing as mp
import sqlite3
import subprocess
import sys
import time
from concurrent import futures
from pathlib import Path

import pytest

from orchestration.render_strict_replay_crash import contender, initialize

HOLDER = """import sys
from orchestration.render_strict_replay_crash import holder
holder(sys.argv[1],sys.argv[2],sys.argv[3])
"""


def wait_file(path, processes=()):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if path.exists():
            return
        if any(p.poll() is not None for p in processes):
            raise AssertionError("Worker exited before signal")
        time.sleep(0.025)
    raise AssertionError("Missing synchronization signal")


@pytest.fixture
def env(tmp_path):
    db = tmp_path / "replay.sqlite3"
    initialize(db)
    return db, tmp_path


def exercise(env, stage):
    db, root = env
    ready = root / "holder.ready"
    holder_process = subprocess.Popen(
        [sys.executable, "-c", HOLDER, str(db), str(ready), stage],
        cwd=Path(__file__).resolve().parents[1],
        stderr=subprocess.PIPE,
    )
    try:
        wait_file(ready, [holder_process])
        with futures.ProcessPoolExecutor(
            max_workers=3, mp_context=mp.get_context("spawn")
        ) as pool:
            signals = [root / f"writer-{i}.ready" for i in range(3)]
            jobs = [pool.submit(contender, str(db), str(signal)) for signal in signals]
            for signal in signals:
                wait_file(signal, [holder_process])
            if stage == "before":
                assert all(not job.done() for job in jobs), (
                    "Writer completed while holder held write lock"
                )
            # Independent probe establishes actual SQLite write-lock contention.
            with sqlite3.connect(
                db,
                timeout=0.1,
                isolation_level=None,
            ) as probe:
                if stage == "before":
                    with pytest.raises(
                        sqlite3.OperationalError,
                        match="locked",
                    ):
                        probe.execute("BEGIN IMMEDIATE")

                else:
                    probe.execute("BEGIN IMMEDIATE")
                    probe.execute("ROLLBACK")
            holder_process.kill()
            holder_process.communicate(timeout=5)
            results = [job.result(timeout=30) for job in jobs]
        return results
    finally:
        if holder_process.poll() is None:
            holder_process.kill()
        holder_process.communicate(timeout=5)


def count(env):
    with sqlite3.connect(env[0]) as db:
        return db.execute("SELECT COUNT(*) FROM replay_probe").fetchone()[0]


def test_before_one_accepted(env):
    assert exercise(env, "before").count("accepted") == 1


def test_before_two_replays(env):
    assert exercise(env, "before").count("replay") == 2


def test_after_three_replays(env):
    assert exercise(env, "after") == ["replay"] * 3


def test_before_rollback(env):
    exercise(env, "before")
    assert count(env) == 1


def test_after_commit_preserved(env):
    exercise(env, "after")
    assert count(env) == 1


def test_integrity(env):
    exercise(env, "before")
    with sqlite3.connect(env[0]) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_restart_replay(env):
    exercise(env, "after")
    assert contender(str(env[0]), str(env[1] / "restart.ready")) == "replay"


def test_fail_closed_no_duplicate(env):
    exercise(env, "before")
    assert count(env) == 1
    assert contender(str(env[0]), str(env[1] / "retry.ready")) == "replay"
