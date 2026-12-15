"""
V3 Concurrent Billing Recovery Tests.

Windows-compatible multiprocessing.

Mock provider only.
"""

import concurrent.futures
import multiprocessing as mp
import sqlite3

import pytest

from orchestration.render_attempt_repository import (
    RenderAttemptRepository,
)
from orchestration.render_billing_concurrent_recovery import (
    ConcurrentBillingRecovery,
)
from orchestration.render_billing_immutable_ledger import (
    ImmutableBillingLedger,
)
from orchestration.render_billing_multiprocess import (
    MultiProcessBilling,
)
from orchestration.render_cost_guard import RenderCostGuard
from orchestration.render_job_repository import (
    JobRepositoryError,
    RenderJobRepository,
)


def worker_recovery(database):

    repo = RenderJobRepository(database)

    return ConcurrentBillingRecovery(repo).inspect_and_record()


@pytest.fixture
def env(tmp_path):

    database = tmp_path / "jobs.sqlite3"

    repo = RenderJobRepository(database)

    job = repo.create_job(
        project_id="p",
        scene_id="s",
        provider="mock",
        model="test",
        request={},
    )

    job_id = job["job_id"]

    attempts = RenderAttemptRepository(repo)

    attempt_id = attempts.create(job_id)

    attempts.bind_remote(
        attempt_id,
        "remote-001",
    )

    result = MultiProcessBilling(repo).record(
        receipt_id="receipt-001",
        job_id=job_id,
        attempt_id=attempt_id,
        provider_job_id="remote-001",
        amount="0.50",
    )

    return (
        database,
        repo,
        job_id,
        result["evidence_id"],
    )


def tamper(env):

    with env[1].connection() as db:
        db.execute(
            """
            UPDATE billing_evidence_v3
            SET amount = '0.99'
            WHERE id = ?
            """,
            (env[3],),
        )


def test_clean_recovery_no_events(env):

    report = ConcurrentBillingRecovery(env[1]).inspect_and_record()

    assert report["issue_count"] == 0
    assert report["chain_valid"]


def test_tampered_evidence_recorded(env):

    tamper(env)

    report = ConcurrentBillingRecovery(env[1]).inspect_and_record()

    assert report["issue_count"] > 0
    assert report["requires_review"]


def test_four_workers_no_duplicate_audit(env):

    tamper(env)

    with concurrent.futures.ProcessPoolExecutor(
        max_workers=4,
        mp_context=mp.get_context("spawn"),
    ) as pool:
        results = list(
            pool.map(
                worker_recovery,
                [str(env[0])] * 4,
            )
        )

    assert all(result["chain_valid"] for result in results)

    ledger = ImmutableBillingLedger(env[1])

    keys = [event["event_key"] for event in ledger.history()]

    assert len(keys) == len(set(keys))


def test_hash_chain_valid(env):

    tamper(env)

    ConcurrentBillingRecovery(env[1]).inspect_and_record()

    ledger = ImmutableBillingLedger(env[1])

    assert ledger.verify_chain()


def test_conflicting_event_rejected(env):

    ledger = ImmutableBillingLedger(env[1])

    ledger.append(
        "event-1",
        "TEST",
        {"value": 1},
    )

    with pytest.raises(JobRepositoryError):
        ledger.append(
            "event-1",
            "TEST",
            {"value": 2},
        )


def test_direct_update_blocked(env):

    ledger = ImmutableBillingLedger(env[1])

    ledger.append(
        "event-1",
        "TEST",
        {"value": 1},
    )

    with pytest.raises(sqlite3.DatabaseError), env[1].connection() as db:
        db.execute(
            """
                UPDATE billing_immutable_events
                SET event_type = 'CHANGED'
                WHERE event_key = 'event-1'
                """
        )


def test_restart_preserves_chain(env):

    tamper(env)

    ConcurrentBillingRecovery(env[1]).inspect_and_record()

    reopened = RenderJobRepository(env[0])

    ledger = ImmutableBillingLedger(reopened)

    assert ledger.verify_chain()
    assert len(ledger.history()) > 0


def test_recovery_never_settles(env):

    repo = env[1]
    job_id = env[2]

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

    with repo.connection() as db:
        before = dict(
            db.execute(
                """
                SELECT state, reserved, actual
                FROM cost_reservations
                WHERE job_id = ?
                """,
                (job_id,),
            ).fetchone()
        )

    tamper(env)

    report = ConcurrentBillingRecovery(repo).inspect_and_record()

    assert report["safe_to_settle"] is False
    assert report["requires_review"] is True

    with repo.connection() as db:
        after = dict(
            db.execute(
                """
                SELECT state, reserved, actual
                FROM cost_reservations
                WHERE job_id = ?
                """,
                (job_id,),
            ).fetchone()
        )

    assert before == after

    assert after["state"] == "RESERVED"
    assert after["reserved"] == "1.00"
    assert after["actual"] is None
