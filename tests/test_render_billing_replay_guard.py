"""
V3 Billing Replay Guard Tests.

All tests use temporary SQLite databases.

No provider API calls.
"""

import pytest

from orchestration.render_attempt_repository import (
    RenderAttemptRepository,
)
from orchestration.render_billing_evidence import (
    BillingEvidence,
)
from orchestration.render_billing_replay_guard import (
    BillingReplayGuard,
)
from orchestration.render_cost_guard import (
    RenderCostGuard,
)
from orchestration.render_job_repository import (
    JobRepositoryError,
    RenderJobRepository,
)
from orchestration.render_verified_settlement_gate import (
    VerifiedSettlementGate,
)


@pytest.fixture
def env(tmp_path):

    repo = RenderJobRepository(tmp_path / "jobs.sqlite3")

    job = repo.create_job(
        project_id="p",
        scene_id="s",
        provider="mock",
        model="test",
        request={},
    )

    job_id = job["job_id"]

    cost = RenderCostGuard(repo)

    cost.set_limits(
        "p",
        project_budget="5.00",
        daily_budget="5.00",
        per_job_budget="2.00",
    )

    cost.reserve(
        job_id,
        "1.00",
        confirmed=True,
    )

    attempts = RenderAttemptRepository(repo)

    attempt_id = attempts.create(job_id)

    attempts.bind_remote(
        attempt_id,
        "mock-remote-1",
    )

    evidence_id = BillingEvidence(repo).record_mock(
        attempt_id,
        "0.50",
        {
            "source": "mock",
        },
    )["id"]

    gate = VerifiedSettlementGate(repo)

    return (
        repo,
        job_id,
        attempt_id,
        evidence_id,
        gate,
    )


def settle(env, receipt_id="receipt-1"):

    return env[4].settle(
        env[1],
        env[2],
        env[3],
        receipt_id,
        "0.50",
    )


def test_mock_evidence_denied(env):

    result = settle(env)

    assert result["authorized"] is False
    assert result["settled"] is False


def test_receipt_not_consumed_on_denial(env):

    result = settle(env)

    assert result["receipt_consumed"] is False

    replay = BillingReplayGuard(env[0])

    assert replay.is_consumed("receipt-1") is False


def test_repeated_denial_no_consumption(env):

    first = settle(env)

    second = settle(env)

    assert first["settled"] is False
    assert second["settled"] is False

    replay = BillingReplayGuard(env[0])

    assert not replay.is_consumed("receipt-1")


def test_reservation_preserved(env):

    settle(env)

    with env[0].connection() as db:
        row = db.execute(
            """
            SELECT state, reserved, actual

            FROM cost_reservations

            WHERE job_id = ?
            """,
            (env[1],),
        ).fetchone()

    assert row["state"] == "RESERVED"
    assert row["reserved"] == "1.00"
    assert row["actual"] is None


def test_denial_audited(env):

    settle(env)

    history = env[4].audit(env[1])

    assert len(history) == 1

    assert history[0]["decision"] == "DENIED"


def test_empty_receipt_rejected(env):

    with pytest.raises(JobRepositoryError):
        settle(
            env,
            receipt_id="",
        )


def test_existing_receipt_rejected(env):

    with env[0].connection() as db:
        db.execute(
            """
            INSERT INTO billing_receipt_consumption (

                receipt_id,
                evidence_id,
                job_id,
                attempt_id,
                consumed_at

            )

            VALUES (?, ?, ?, ?, ?)
            """,
            (
                "receipt-1",
                999,
                "other-job",
                "other-attempt",
                "2026-01-01T00:00:00+00:00",
            ),
        )

    with pytest.raises(JobRepositoryError):
        settle(env)


def test_reopen_keeps_audit(env):

    settle(env)

    reopened = RenderJobRepository(env[0].database)

    gate = VerifiedSettlementGate(reopened)

    history = gate.audit(env[1])

    assert len(history) == 1

    assert history[0]["decision"] == "DENIED"
