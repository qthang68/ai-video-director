"""Windows subprocess crash tests for SQLite COMMIT boundaries."""

import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from orchestration.render_replay_commit_crash import initialize, record

CHILD = """import sys
from orchestration.render_replay_commit_crash import crash_worker
crash_worker(sys.argv[1],sys.argv[2],sys.argv[3],sys.argv[4])
"""


@pytest.fixture
def env(tmp_path):
    database = tmp_path / "replay.sqlite3"
    initialize(database)
    return database, tmp_path


def inject(env, stage):
    database, root = env
    ready = root / (stage + ".ready")
    result = subprocess.run(
        [sys.executable, "-c", CHILD, str(database), "same-id", stage, str(ready)],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 93, result.stderr
    assert ready.read_text(encoding="utf-8") == stage


def count(env):
    with sqlite3.connect(env[0]) as db:
        return db.execute("SELECT COUNT(*) FROM replay_crash_probe").fetchone()[0]


def test_before_commit_rollback(env):
    inject(env, "before")
    assert count(env) == 0


def test_after_commit_persists(env):
    inject(env, "after")
    assert count(env) == 1


def test_before_commit_recovery(env):
    inject(env, "before")
    assert record(env[0], "same-id") == "accepted"


def test_after_commit_replay(env):
    inject(env, "after")
    assert record(env[0], "same-id") == "replay"


def test_exactly_once_after_recovery(env):
    inject(env, "before")
    assert record(env[0], "same-id") == "accepted"
    assert record(env[0], "same-id") == "replay"
    assert count(env) == 1


def test_sqlite_integrity(env):
    inject(env, "before")
    with sqlite3.connect(env[0]) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_restart_persistence(env):
    inject(env, "after")
    assert record(env[0], "same-id") == "replay"


def test_fail_closed_no_authorization(env):
    inject(env, "after")
    assert count(env) == 1
    assert record(env[0], "same-id") != "accepted"
