import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from orchestration.render_atomic_checkpoint_recovery import AtomicCheckpointRecovery
from orchestration.render_replay_ledger_integrity import LedgerIntegrityError

CHILD = """import sys
from orchestration.render_checkpoint_crash_boundaries import inject
inject(sys.argv[1],sys.argv[2],bytes.fromhex(sys.argv[3]),sys.argv[4])
"""


@pytest.fixture
def env(tmp_path):
    ledger = AtomicCheckpointRecovery(
        tmp_path / "ledger.sqlite3", tmp_path / "anchor.json", b"k" * 32
    )
    ledger.bootstrap()
    return ledger


def crash(ledger, stage):
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            CHILD,
            str(ledger.database),
            str(ledger.anchor),
            ledger.secret.hex(),
            stage,
        ],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 93, result.stderr


def count(ledger):
    with sqlite3.connect(ledger.database) as db:
        return db.execute("SELECT COUNT(*) FROM replay_audit").fetchone()[0]


def test_before_commit_no_row(env):
    crash(env, "BEFORE_COMMIT")
    assert count(env) == 0


def test_before_commit_anchor_unchanged(env):
    crash(env, "BEFORE_COMMIT")
    assert env.inspect_recovery()["status"] == "CONSISTENT"


def test_after_commit_row_persists(env):
    crash(env, "AFTER_COMMIT")
    assert count(env) == 1


def test_after_commit_requires_reconciliation(env):
    crash(env, "AFTER_COMMIT")
    assert env.inspect_recovery()["status"] == "RECONCILIATION_REQUIRED"


def test_before_replace_anchor_unchanged(env):
    crash(env, "BEFORE_REPLACE")
    assert env.inspect_recovery()["status"] == "RECONCILIATION_REQUIRED"


def test_after_replace_consistent(env):
    crash(env, "AFTER_REPLACE")
    assert env.inspect_recovery()["status"] == "CONSISTENT"


def test_no_automatic_reconciliation(env):
    crash(env, "AFTER_COMMIT")
    with pytest.raises(LedgerIntegrityError):
        env.reconcile()


def test_fail_closed_and_integrity(env):
    crash(env, "AFTER_COMMIT")
    assert env.inspect_recovery()["safe_to_settle"] is False
    with sqlite3.connect(env.database) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
