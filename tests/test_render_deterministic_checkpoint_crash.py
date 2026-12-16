import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from orchestration.render_atomic_checkpoint_recovery import AtomicCheckpointRecovery

CHILD = """import sys
from orchestration.render_deterministic_checkpoint_crash import worker
worker(sys.argv[1],sys.argv[2],bytes.fromhex(sys.argv[3]),sys.argv[4],sys.argv[5])
"""


@pytest.fixture
def ledger(tmp_path):
    obj = AtomicCheckpointRecovery(
        tmp_path / "ledger.db", tmp_path / "anchor.json", b"k" * 32
    )
    obj.bootstrap()
    return obj


def crash(ledger, stage):
    signal = ledger.database.parent / "crash.signal"
    p = subprocess.run(
        [
            sys.executable,
            "-c",
            CHILD,
            str(ledger.database),
            str(ledger.anchor),
            ledger.secret.hex(),
            stage,
            str(signal),
        ],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert p.returncode == 93, p.stderr
    assert signal.read_text() == stage


def count(ledger):
    with sqlite3.connect(ledger.database) as db:
        return db.execute("SELECT COUNT(*) FROM replay_audit").fetchone()[0]


def test_before_commit_rollback(ledger):
    crash(ledger, "BEFORE_COMMIT")
    assert count(ledger) == 0


def test_before_commit_consistent(ledger):
    crash(ledger, "BEFORE_COMMIT")
    assert ledger.inspect_recovery()["status"] == "CONSISTENT"


def test_after_commit_persists(ledger):
    crash(ledger, "AFTER_COMMIT")
    assert count(ledger) == 1


def test_after_commit_behind(ledger):
    crash(ledger, "AFTER_COMMIT")
    assert ledger.inspect_recovery()["status"] == "RECONCILIATION_REQUIRED"


def test_before_anchor_behind(ledger):
    crash(ledger, "BEFORE_ANCHOR")
    assert ledger.inspect_recovery()["status"] == "RECONCILIATION_REQUIRED"


def test_after_anchor_consistent(ledger):
    crash(ledger, "AFTER_ANCHOR")
    assert ledger.inspect_recovery()["status"] == "CONSISTENT"


def test_restart_deterministic(ledger):
    crash(ledger, "AFTER_COMMIT")
    reopened = AtomicCheckpointRecovery(ledger.database, ledger.anchor, ledger.secret)
    assert reopened.inspect_recovery()["status"] == "RECONCILIATION_REQUIRED"


def test_fail_closed(ledger):
    crash(ledger, "AFTER_COMMIT")
    assert ledger.inspect_recovery()["safe_to_settle"] is False
