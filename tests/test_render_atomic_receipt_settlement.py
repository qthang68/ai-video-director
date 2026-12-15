import pytest

from orchestration.render_atomic_receipt_settlement import (
    AtomicReceiptSettlement,
)
from orchestration.render_attempt_repository import (
    RenderAttemptRepository,
)
from orchestration.render_billing_evidence import (
    BillingEvidence,
)
from orchestration.render_cost_guard import RenderCostGuard
from orchestration.render_job_repository import (
    JobRepositoryError,
    RenderJobRepository,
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

    guard = RenderCostGuard(repo)

    guard.set_limits(
        "p",
        project_budget="5.00",
        daily_budget="5.00",
        per_job_budget="2.00",
    )

    guard.reserve(
        job_id,
        "1.00",
        confirmed=True,
    )

    attempts = RenderAttemptRepository(repo)

    attempt_id = attempts.create(job_id)

    attempts.bind_remote(
        attempt_id,
        "mock-remote",
    )

    evidence_id = BillingEvidence(repo).record_mock(
        attempt_id,
        "0.50",
        {"source": "mock"},
    )["id"]

    service = AtomicReceiptSettlement(repo)

    return repo, job_id, attempt_id, evidence_id, service


def settle(env, receipt_id="receipt-1"):

    return env[4].settle_mock(
        job_id=env[1],
        attempt_id=env[2],
        provider_job_id="mock-remote",
        receipt_id=receipt_id,
        evidence_id=env[3],
        actual_cost="0.50",
    )


def test_atomic_settlement_success(env):

    result = settle(env)

    assert result["settled"]
    assert result["receipt_consumed"]


def test_receipt_consumed_once(env):

    settle(env)

    with pytest.raises(JobRepositoryError):
        settle(env)


def test_settlement_and_consumption_consistent(env):

    settle(env)

    with env[0].connection() as db:
        reservation = db.execute(
            """
            SELECT state, actual
            FROM cost_reservations
            WHERE job_id = ?
            """,
            (env[1],),
        ).fetchone()

        consumed = db.execute(
            """
            SELECT COUNT(*)
            FROM billing_receipt_consumption
            """
        ).fetchone()[0]

        audit = db.execute(
            """
            SELECT COUNT(*)
            FROM atomic_receipt_settlement_audit
            """
        ).fetchone()[0]

    assert reservation["state"] == "SETTLED"
    assert reservation["actual"] == "0.50"
    assert consumed == 1
    assert audit == 1


def test_provider_mismatch_rejected(env):

    with pytest.raises(JobRepositoryError):
        env[4].settle_mock(
            job_id=env[1],
            attempt_id=env[2],
            provider_job_id="wrong-provider-job",
            receipt_id="receipt-1",
            evidence_id=env[3],
            actual_cost="0.50",
        )


def test_duplicate_evidence_rejected(env):

    settle(env)

    with pytest.raises(JobRepositoryError):
        settle(env, "receipt-2")


def test_cost_overrun_rejected(env):

    with pytest.raises(JobRepositoryError):
        env[4].settle_mock(
            job_id=env[1],
            attempt_id=env[2],
            provider_job_id="mock-remote",
            receipt_id="receipt-1",
            evidence_id=env[3],
            actual_cost="2.00",
        )


def test_failed_settlement_does_not_consume(env):

    with pytest.raises(JobRepositoryError):
        env[4].settle_mock(
            job_id=env[1],
            attempt_id=env[2],
            provider_job_id="wrong",
            receipt_id="receipt-1",
            evidence_id=env[3],
            actual_cost="0.50",
        )

    with env[0].connection() as db:
        count = db.execute(
            """
            SELECT COUNT(*)
            FROM billing_receipt_consumption
            """
        ).fetchone()[0]

    assert count == 0


def test_reopen_preserves_settlement(env):

    settle(env)

    reopened = RenderJobRepository(env[0].database)

    with reopened.connection() as db:
        state = db.execute(
            """
            SELECT state
            FROM cost_reservations
            WHERE job_id = ?
            """,
            (env[1],),
        ).fetchone()["state"]

        count = db.execute(
            """
            SELECT COUNT(*)
            FROM billing_receipt_consumption
            """
        ).fetchone()[0]

    assert state == "SETTLED"
    assert count == 1
