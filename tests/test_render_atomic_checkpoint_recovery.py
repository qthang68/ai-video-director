import sqlite3

import pytest

from orchestration.render_atomic_checkpoint_recovery import AtomicCheckpointRecovery
from orchestration.render_replay_ledger_integrity import LedgerIntegrityError, digest


@pytest.fixture
def env(tmp_path):
    x = AtomicCheckpointRecovery(
        tmp_path / "ledger.db", tmp_path / "anchor.json", b"k" * 32
    )
    x.bootstrap()
    return x


def pending(x):
    with sqlite3.connect(x.database) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "INSERT INTO replay_audit VALUES (?,?,?,?)",
            (1, "one", "0" * 64, digest("0" * 64, "one")),
        )


def test_empty_consistent(env):
    assert env.inspect_recovery()["status"] == "CONSISTENT"


def test_committed_without_anchor_requires_review(env):
    pending(env)
    assert env.inspect_recovery()["status"] == "RECONCILIATION_REQUIRED"


def test_fail_closed_on_pending(env):
    pending(env)
    assert env.inspect_recovery()["safe_to_settle"] is False


def test_no_auto_reconciliation(env):
    pending(env)
    with pytest.raises(LedgerIntegrityError):
        env.reconcile()


def test_atomic_anchor_write(env):
    env.atomic_anchor(0, "0" * 64)
    assert env.inspect_recovery()["status"] == "CONSISTENT"


def test_nonmonotonic_rejected(env):
    env.atomic_anchor(1, "a" * 64)
    with pytest.raises(LedgerIntegrityError):
        env.atomic_anchor(0, "0" * 64)


def test_rollback_detected(env):
    env.atomic_anchor(1, "a" * 64)
    assert env.inspect_recovery()["status"] == "TAMPER_OR_ROLLBACK"


def test_tamper_detected(env):
    pending(env)
    with sqlite3.connect(env.database) as db:
        db.execute("UPDATE replay_audit SET identity='evil'")
    with pytest.raises(LedgerIntegrityError):
        env.inspect_recovery()
