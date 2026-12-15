"""
V3 External Hash Checkpoint Tests.

Uses SQLite tmp_path and local JSON checkpoints.

No provider API calls.
"""

import json

import pytest

from orchestration.render_billing_immutable_ledger import (
    ImmutableBillingLedger,
)
from orchestration.render_external_hash_checkpoint import (
    ExternalHashCheckpoint,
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
        "BILLING_RECOVERY",
        {"status": "review"},
    )

    checkpoint = ExternalHashCheckpoint(
        repo,
        tmp_path / "external_checkpoint.json",
    )

    return repo, ledger, checkpoint


def test_checkpoint_created(env):

    result = env[2].create()

    assert result["sequence"] == 1

    assert len(result["event_hash"]) == 64


def test_checkpoint_verification(env):

    env[2].create()

    result = env[2].verify()

    assert result["verified"] is True


def test_missing_checkpoint_fails_closed(env):

    result = env[2].verify()

    assert result["verified"] is False
    assert result["safe_to_settle"] is False


def test_checkpoint_survives_restart(env):

    env[2].create()

    reopened = RenderJobRepository(env[0].database)

    checkpoint = ExternalHashCheckpoint(
        reopened,
        env[2].path,
    )

    assert checkpoint.verify()["verified"]


def test_checkpoint_hash_mismatch_detected(env):

    env[2].create()

    payload = env[2].load()

    payload["event_hash"] = "f" * 64

    env[2].path.write_text(
        json.dumps(payload),
        encoding="utf-8",
    )

    result = env[2].verify()

    assert result["verified"] is False


def test_database_rollback_detected(env):

    env[2].create()

    env[1].append(
        "event-002",
        "BILLING_RECOVERY",
        {"status": "review"},
    )

    env[2].create()

    # Simulate database rollback using a fresh DB.
    # Keep the newer external checkpoint.

    rollback_repo = RenderJobRepository(env[2].path.parent / "rollback.sqlite3")

    rollback_ledger = ImmutableBillingLedger(rollback_repo)

    rollback_ledger.append(
        "event-001",
        "BILLING_RECOVERY",
        {"status": "review"},
    )

    checkpoint = ExternalHashCheckpoint(
        rollback_repo,
        env[2].path,
    )

    result = checkpoint.verify()

    assert result["verified"] is False
    assert "rollback" in result["reason"].lower()


def test_checkpoint_advances_with_new_events(env):

    env[2].create()

    env[1].append(
        "event-002",
        "BILLING_RECOVERY",
        {"status": "review"},
    )

    result = env[2].create()

    assert result["sequence"] == 2

    assert env[2].verify()["verified"]


def test_checkpoint_never_authorizes_settlement(env):

    env[2].create()

    result = env[2].verify()

    assert result["verified"] is True
    assert result["safe_to_settle"] is False
