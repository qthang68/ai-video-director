"""
V3 Monotonic Checkpoint Tests.

Tests:
1. Checkpoint creation
2. Monotonic sequence
3. Checkpoint rollback detection
4. Hash mismatch detection
5. Restart persistence
6. Fail-closed settlement
7. Invalid checkpoint rejection
8. Database rollback detection

Environment:
- Windows compatible
- Python 3.14+
- SQLite tmp_path
- No paid provider API calls
"""

from __future__ import annotations

import json

import pytest

from orchestration.render_billing_immutable_ledger import (
    ImmutableBillingLedger,
)
from orchestration.render_checkpoint_monotonic import (
    MonotonicCheckpoint,
)
from orchestration.render_job_repository import (
    RenderJobRepository,
)

# ---------------------------------------------------------
# Test fixture
# ---------------------------------------------------------


@pytest.fixture
def env(tmp_path):

    database = tmp_path / "jobs.sqlite3"

    repo = RenderJobRepository(database)

    ledger = ImmutableBillingLedger(repo)

    # Create initial audit event.
    ledger.append(
        "event-001",
        "TEST",
        {
            "value": 1,
        },
    )

    checkpoint_path = tmp_path / "checkpoint.json"

    checkpoint = MonotonicCheckpoint(
        repo,
        checkpoint_path,
    )

    return (
        repo,
        ledger,
        checkpoint,
    )


# ---------------------------------------------------------
# Test 1: Checkpoint creation
# ---------------------------------------------------------


def test_checkpoint_created(env):

    repo, ledger, checkpoint = env

    result = checkpoint.update()

    assert result["sequence"] == 1

    assert len(result["event_hash"]) == 64

    verification = checkpoint.verify()

    assert verification["verified"] is True


# ---------------------------------------------------------
# Test 2: Monotonic sequence
# ---------------------------------------------------------


def test_monotonic_sequence(env):

    repo, ledger, checkpoint = env

    first = checkpoint.update()

    assert first["sequence"] == 1

    ledger.append(
        "event-002",
        "TEST",
        {
            "value": 2,
        },
    )

    second = checkpoint.update()

    assert second["sequence"] == 2

    assert second["sequence"] > first["sequence"]

    assert checkpoint.verify()["verified"] is True


# ---------------------------------------------------------
# Test 3: Checkpoint rollback detection
# ---------------------------------------------------------


def test_checkpoint_rollback_detected(env):

    repo, ledger, checkpoint = env

    # Save checkpoint at sequence 1.
    old_checkpoint = checkpoint.update()

    # Advance audit chain.
    ledger.append(
        "event-002",
        "TEST",
        {
            "value": 2,
        },
    )

    checkpoint.update()

    # Simulate checkpoint rollback.
    checkpoint.path.write_text(
        json.dumps(old_checkpoint),
        encoding="utf-8",
    )

    verification = checkpoint.verify()

    assert verification["verified"] is False

    assert verification["safe_to_settle"] is False


# ---------------------------------------------------------
# Test 4: Hash mismatch detection
# ---------------------------------------------------------


def test_hash_mismatch_detected(env):

    repo, ledger, checkpoint = env

    checkpoint.update()

    payload = checkpoint._load()

    # Simulate checkpoint tampering.
    payload["event_hash"] = "f" * 64

    checkpoint.path.write_text(
        json.dumps(payload),
        encoding="utf-8",
    )

    verification = checkpoint.verify()

    assert verification["verified"] is False

    assert verification["safe_to_settle"] is False


# ---------------------------------------------------------
# Test 5: Restart persistence
# ---------------------------------------------------------


def test_restart_persistence(env):

    repo, ledger, checkpoint = env

    checkpoint.update()

    # Reopen SQLite repository.
    reopened = RenderJobRepository(repo.database)

    restored_checkpoint = MonotonicCheckpoint(
        reopened,
        checkpoint.path,
    )

    verification = restored_checkpoint.verify()

    assert verification["verified"] is True

    assert verification["safe_to_settle"] is False


# ---------------------------------------------------------
# Test 6: Settlement remains fail-closed
# ---------------------------------------------------------


def test_never_authorizes_settlement(env):

    repo, ledger, checkpoint = env

    checkpoint.update()

    verification = checkpoint.verify()

    assert verification["verified"] is True

    # Valid checkpoint does not authorize billing.
    assert verification["safe_to_settle"] is False


# ---------------------------------------------------------
# Test 7: Invalid checkpoint rejection
# ---------------------------------------------------------


def test_invalid_checkpoint_rejected(env):

    repo, ledger, checkpoint = env

    checkpoint.update()

    # Replace checkpoint with invalid JSON.
    checkpoint.path.write_text(
        "invalid-json",
        encoding="utf-8",
    )

    verification = checkpoint.verify()

    assert verification["verified"] is False

    assert verification["safe_to_settle"] is False


# ---------------------------------------------------------
# Test 8: Database rollback detection
# ---------------------------------------------------------


def test_database_rollback_detected(env):

    repo, ledger, checkpoint = env

    checkpoint.update()

    # Advance to sequence 2.
    ledger.append(
        "event-002",
        "TEST",
        {
            "value": 2,
        },
    )

    checkpoint.update()

    # Create a separate database representing
    # an older database state.
    rollback_database = checkpoint.path.parent / "rollback.sqlite3"

    rollback_repo = RenderJobRepository(rollback_database)

    rollback_ledger = ImmutableBillingLedger(rollback_repo)

    # Only sequence 1 exists.
    rollback_ledger.append(
        "event-001",
        "TEST",
        {
            "value": 1,
        },
    )

    # Compare older database against newer checkpoint.
    rollback_checkpoint = MonotonicCheckpoint(
        rollback_repo,
        checkpoint.path,
    )

    verification = rollback_checkpoint.verify()

    assert verification["verified"] is False

    assert verification["safe_to_settle"] is False

    assert "rollback" in verification["reason"].lower()
