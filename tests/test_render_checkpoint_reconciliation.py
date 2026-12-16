"""
V3 Checkpoint Recovery Reconciliation Tests.

Windows compatible.
SQLite tmp_path only.
No paid provider calls.
"""

import json

import pytest

from orchestration.render_billing_immutable_ledger import (
    ImmutableBillingLedger,
)
from orchestration.render_checkpoint_monotonic import (
    MonotonicCheckpoint,
)
from orchestration.render_checkpoint_reconciliation import (
    CheckpointReconciliation,
)
from orchestration.render_job_repository import (
    RenderJobRepository,
)


@pytest.fixture
def env(tmp_path):

    repo = RenderJobRepository(tmp_path / "jobs.sqlite3")

    ledger = ImmutableBillingLedger(repo)

    ledger.append(
        "event-001",
        "TEST",
        {"value": 1},
    )

    checkpoint = MonotonicCheckpoint(
        repo,
        tmp_path / "checkpoint.json",
    )

    checkpoint.update()

    return repo, ledger, checkpoint


def inspect(env):
    return CheckpointReconciliation(
        env[0],
        env[2].path,
    ).inspect()


def test_consistent_checkpoint(env):
    assert inspect(env)["status"] == "CONSISTENT"


def test_missing_checkpoint(env):
    env[2].path.unlink()

    assert inspect(env)["status"] == "CHECKPOINT_MISSING"


def test_invalid_checkpoint(env):
    env[2].path.write_text(
        "invalid-json",
        encoding="utf-8",
    )

    assert inspect(env)["status"] == "CHECKPOINT_INVALID"


def test_checkpoint_behind_chain(env):
    env[1].append(
        "event-002",
        "TEST",
        {"value": 2},
    )

    assert inspect(env)["status"] == "CHECKPOINT_BEHIND_CHAIN"


def test_checkpoint_ahead_of_state(env):
    env[1].append(
        "event-002",
        "TEST",
        {"value": 2},
    )

    head = env[1].history()[-1]

    env[2].path.write_text(
        json.dumps(
            {
                "version": 1,
                "sequence": 2,
                "event_hash": head["event_hash"],
            }
        ),
        encoding="utf-8",
    )

    assert inspect(env)["status"] == "CHECKPOINT_AHEAD_OF_STATE"


def test_checkpoint_rollback(env):
    old = env[2]._load()

    env[1].append(
        "event-002",
        "TEST",
        {"value": 2},
    )

    env[2].update()

    env[2].path.write_text(
        json.dumps(old),
        encoding="utf-8",
    )

    assert inspect(env)["status"] == "CHECKPOINT_ROLLBACK"


def test_database_rollback(env):
    env[1].append(
        "event-002",
        "TEST",
        {"value": 2},
    )

    env[2].update()

    rollback_repo = RenderJobRepository(env[2].path.parent / "rollback.sqlite3")

    ImmutableBillingLedger(rollback_repo).append(
        "event-001",
        "TEST",
        {"value": 1},
    )

    report = CheckpointReconciliation(
        rollback_repo,
        env[2].path,
    ).inspect()

    assert report["status"] == "DATABASE_ROLLBACK"


def test_reconciliation_never_settles(env):
    report = inspect(env)

    assert report["safe_to_settle"] is False
    assert report["automatic_repair"] is False
