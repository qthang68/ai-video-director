"""
V3 Multi-Process Billing Tests.

Windows-compatible multiprocessing.

No paid provider calls.
"""

import concurrent.futures
import multiprocessing as mp

import pytest

from orchestration.render_attempt_repository import (
    RenderAttemptRepository,
)
from orchestration.render_billing_multiprocess import (
    MultiProcessBilling,
)
from orchestration.render_job_repository import (
    JobRepositoryError,
    RenderJobRepository,
)


def worker_record(args):

    database, job_id, attempt_id = args

    repo = RenderJobRepository(database)

    billing = MultiProcessBilling(repo)

    return billing.record(
        receipt_id="receipt-001",
        job_id=job_id,
        attempt_id=attempt_id,
        provider_job_id="remote-001",
        amount="0.50",
    )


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

    MultiProcessBilling(repo)

    return database, job_id, attempt_id


def record(env, amount="0.50", receipt_id="receipt-001"):

    repo = RenderJobRepository(env[0])

    return MultiProcessBilling(repo).record(
        receipt_id=receipt_id,
        job_id=env[1],
        attempt_id=env[2],
        provider_job_id="remote-001",
        amount=amount,
    )


def test_single_observation(env):

    result = record(env)

    assert result["idempotent"] is False


def test_repeat_observation_idempotent(env):

    first = record(env)

    second = record(env)

    assert first["evidence_id"] == second["evidence_id"]

    assert second["idempotent"] is True


def test_four_processes_one_evidence(env):

    args = [
        (
            str(env[0]),
            env[1],
            env[2],
        )
    ] * 4

    with concurrent.futures.ProcessPoolExecutor(
        max_workers=4,
        mp_context=mp.get_context("spawn"),
    ) as pool:
        results = list(pool.map(worker_record, args))

    evidence_ids = {result["evidence_id"] for result in results}

    assert len(evidence_ids) == 1

    assert sum(not result["idempotent"] for result in results) == 1


def test_conflicting_amount_rejected(env):

    record(env)

    with pytest.raises(JobRepositoryError):
        record(
            env,
            amount="0.75",
        )


def test_conflicting_receipt_id_rejected(env):

    record(env)

    with pytest.raises(JobRepositoryError):
        record(
            env,
            receipt_id="receipt-002",
        )


def test_restart_persistence(env):

    first = record(env)

    reopened = RenderJobRepository(env[0])

    billing = MultiProcessBilling(reopened)

    second = billing.record(
        receipt_id="receipt-001",
        job_id=env[1],
        attempt_id=env[2],
        provider_job_id="remote-001",
        amount="0.50",
    )

    assert first["evidence_id"] == second["evidence_id"]

    assert second["idempotent"] is True


def test_no_duplicate_evidence(env):

    record(env)

    record(env)

    with RenderJobRepository(env[0]).connection() as db:
        count = db.execute(
            """
            SELECT COUNT(*)
            FROM billing_evidence_v3
            """
        ).fetchone()[0]

    assert count == 1


def test_mock_evidence_never_trusted(env):

    result = record(env)

    assert result["trusted"] is False

    with RenderJobRepository(env[0]).connection() as db:
        row = db.execute(
            """
            SELECT authenticated
            FROM billing_evidence_v3
            WHERE id = ?
            """,
            (result["evidence_id"],),
        ).fetchone()

    assert row["authenticated"] == 0
