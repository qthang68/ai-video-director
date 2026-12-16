"""Windows spawn-safe replay crash recovery tests."""

import multiprocessing
import sqlite3
import subprocess
import sys
from concurrent import futures
from pathlib import Path

import pytest

from orchestration.render_concurrent_replay_crash import contender, initialize

CHILD = """import sys
from orchestration.render_concurrent_replay_crash import holder
holder(sys.argv[1],sys.argv[2],sys.argv[3])
"""


@pytest.fixture
def env(tmp_path):
    db = tmp_path / "replay.sqlite3"
    initialize(db)
    return db, tmp_path


def exercise(env, stage):
    db, root = env
    signal = root / "holder.ready"
    p = subprocess.run(
        [sys.executable, "-c", CHILD, str(db), stage, str(signal)],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert p.returncode == 93, p.stderr
    assert signal.read_text(encoding="utf-8") == stage
    with futures.ProcessPoolExecutor(
        max_workers=3, mp_context=multiprocessing.get_context("spawn")
    ) as pool:
        results = list(pool.map(contender, [str(db)] * 3))
    return results


def count(env):
    with sqlite3.connect(env[0]) as db:
        return db.execute("SELECT COUNT(*) FROM replay_probe").fetchone()[0]


def test_before_one_accept(env):
    assert exercise(env, "before").count("accepted") == 1


def test_before_two_replays(env):
    assert exercise(env, "before").count("replay") == 2


def test_after_all_replays(env):
    assert exercise(env, "after") == ["replay"] * 3


def test_before_rollback_and_recovery(env):
    assert len(exercise(env, "before")) == 3
    assert count(env) == 1


def test_after_commit_persists(env):
    exercise(env, "after")
    assert count(env) == 1


def test_sqlite_integrity(env):
    exercise(env, "before")
    with sqlite3.connect(env[0]) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_restart_replay(env):
    exercise(env, "after")
    assert contender(str(env[0])) == "replay"


def test_fail_closed_no_duplicate(env):
    exercise(env, "before")
    assert contender(str(env[0])) == "replay"
    assert count(env) == 1
