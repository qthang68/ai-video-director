"""
V3 Atomic Settlement Crash Injection Tests.

Uses real subprocess termination.

No paid provider calls.
"""

import os
import subprocess
import sys
from pathlib import Path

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
from orchestration.render_cost_guard import (
    RenderCostGuard,
)
from orchestration.render_job_repository import (
    RenderJobRepository,
)

CHILD = """
import sys

from orchestration.render_job_repository import (
    RenderJobRepository,
)

from orchestration.render_atomic_receipt_settlement import (
    AtomicReceiptSettlement,
)

repo = RenderJobRepository(sys.argv[1])

service = AtomicReceiptSettlement(repo)

service.settle_mock(
    job_id=sys.argv[2],
    attempt_id=sys.argv[3],
    provider_job_id="mock-remote",
    receipt_id="receipt-crash-test",
    evidence_id=int(sys.argv[4]),
    actual_cost="0.50",
)
"""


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
        "mock-remote",
    )

    evidence_id = BillingEvidence(repo).record_mock(
        attempt_id,
        "0.50",
        {"source": "mock"},
    )["id"]

    AtomicReceiptSettlement(repo)

    return (
        database,
        job_id,
        attempt_id,
        evidence_id,
    )


def run_crash(env, point):

    database, job_id, attempt_id, evidence_id = env

    environment = os.environ.copy()

    environment.update(
        {
            "AIVIDEO_TEST_CRASH_ENABLED": "1",
            "AIVIDEO_TEST_CRASH_POINT": point,
            "AIVIDEO_TEST_PROVIDER": "mock",
        }
    )

    root = Path(__file__).resolve().parents[1]

    environment["PYTHONPATH"] = os.pathsep.join(
        filter(
            None,
            [
                str(root),
                environment.get("PYTHONPATH"),
            ],
        )
    )

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            CHILD,
            str(database),
            job_id,
            attempt_id,
            str(evidence_id),
        ],
        cwd=root,
        env=environment,
        capture_output=True,
        text=True,
        timeout=20,
    )

    assert result.returncode == 91, result.stdout + result.stderr


def inspect(env):

    database, job_id, _, _ = env

    repo = RenderJobRepository(database)

    with repo.connection() as db:
        reservation = db.execute(
            """
            SELECT state, actual

            FROM cost_reservations

            WHERE job_id = ?
            """,
            (job_id,),
        ).fetchone()

        consumption = db.execute(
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

    return (
        reservation["state"],
        reservation["actual"],
        consumption,
        audit,
    )


@pytest.mark.parametrize(
    "point",
    [
        "AFTER_RESERVATION_UPDATE",
        "AFTER_RECEIPT_CONSUMPTION",
        "AFTER_AUDIT_INSERT",
    ],
)
def test_crash_before_commit_rolls_back(env, point):

    run_crash(env, point)

    assert inspect(env) == (
        "RESERVED",
        None,
        0,
        0,
    )


def test_crash_after_commit_preserves_all(env):

    run_crash(
        env,
        "AFTER_COMMIT",
    )

    assert inspect(env) == (
        "SETTLED",
        "0.50",
        1,
        1,
    )


def test_recovery_database_integrity(env):

    run_crash(
        env,
        "AFTER_RECEIPT_CONSUMPTION",
    )

    repo = RenderJobRepository(env[0])

    with repo.connection() as db:
        result = db.execute("PRAGMA integrity_check").fetchone()[0]

    assert result == "ok"


def test_crash_does_not_consume_receipt(env):

    run_crash(
        env,
        "AFTER_AUDIT_INSERT",
    )

    assert inspect(env)[2] == 0


def test_crash_does_not_settle_cost(env):

    run_crash(
        env,
        "AFTER_RESERVATION_UPDATE",
    )

    assert inspect(env)[0] == "RESERVED"


def test_after_commit_audit_consistent(env):

    run_crash(
        env,
        "AFTER_COMMIT",
    )

    state, actual, consumption, audit = inspect(env)

    assert state == "SETTLED"
    assert actual == "0.50"
    assert consumption == audit == 1
