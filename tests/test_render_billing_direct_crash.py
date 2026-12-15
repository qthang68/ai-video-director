"""
V3 Direct Billing Crash Injection Tests.

Real subprocess termination inside
MultiProcessBilling.record().

Windows-compatible.
Mock provider only.
"""

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from orchestration.render_attempt_repository import (
    RenderAttemptRepository,
)
from orchestration.render_billing_crash_recovery import (
    BillingCrashRecovery,
)
from orchestration.render_billing_multiprocess import (
    MultiProcessBilling,
)
from orchestration.render_job_repository import (
    RenderJobRepository,
)

CHILD = """
import sys

from orchestration.render_job_repository import (
    RenderJobRepository,
)

from orchestration.render_billing_multiprocess import (
    MultiProcessBilling,
)

repo = RenderJobRepository(sys.argv[1])

billing = MultiProcessBilling(repo)

billing.record(
    receipt_id="receipt-crash-001",
    job_id=sys.argv[2],
    attempt_id=sys.argv[3],
    provider_job_id="remote-001",
    amount="0.50",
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

    attempts = RenderAttemptRepository(repo)

    attempt_id = attempts.create(job_id)

    attempts.bind_remote(
        attempt_id,
        "remote-001",
    )

    MultiProcessBilling(repo)

    return database, job_id, attempt_id


def run_crash(env, point):

    database, job_id, attempt_id = env

    environment = os.environ.copy()

    environment.update(
        {
            "AIVIDEO_BILLING_CRASH_ENABLED": "1",
            "AIVIDEO_BILLING_CRASH_PROVIDER": "mock",
            "AIVIDEO_BILLING_CRASH_POINT": point,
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
        ],
        cwd=root,
        env=environment,
        capture_output=True,
        text=True,
        timeout=20,
    )

    assert result.returncode == 92, result.stdout + result.stderr


def inspect(env):

    database, _, _ = env

    with sqlite3.connect(database) as db:
        evidence = db.execute(
            """
            SELECT COUNT(*)
            FROM billing_evidence_v3
            """
        ).fetchone()[0]

        identities = db.execute(
            """
            SELECT COUNT(*)
            FROM billing_receipt_identity_v3
            """
        ).fetchone()[0]

    return evidence, identities


def test_crash_after_evidence_rolls_back(env):

    run_crash(
        env,
        "AFTER_EVIDENCE_INSERT",
    )

    assert inspect(env) == (0, 0)


def test_crash_after_identity_rolls_back(env):

    run_crash(
        env,
        "AFTER_IDENTITY_INSERT",
    )

    assert inspect(env) == (0, 0)


def test_crash_after_commit_preserves_both(env):

    run_crash(
        env,
        "AFTER_COMMIT",
    )

    assert inspect(env) == (1, 1)


def test_no_orphan_after_evidence_crash(env):

    run_crash(
        env,
        "AFTER_EVIDENCE_INSERT",
    )

    repo = RenderJobRepository(env[0])

    report = BillingCrashRecovery(repo).inspect()

    assert report["orphan_evidence"] == []


def test_no_orphan_after_identity_crash(env):

    run_crash(
        env,
        "AFTER_IDENTITY_INSERT",
    )

    repo = RenderJobRepository(env[0])

    report = BillingCrashRecovery(repo).inspect()

    assert report["orphan_evidence"] == []
    assert report["missing_evidence"] == []


def test_integrity_after_crash(env):

    run_crash(
        env,
        "AFTER_IDENTITY_INSERT",
    )

    with sqlite3.connect(env[0]) as db:
        result = db.execute("PRAGMA integrity_check").fetchone()[0]

    assert result == "ok"


def test_restart_preserves_committed_data(env):

    run_crash(
        env,
        "AFTER_COMMIT",
    )

    reopened = RenderJobRepository(env[0])

    report = BillingCrashRecovery(reopened).inspect()

    assert report["evidence_count"] == 1
    assert report["identity_count"] == 1


def test_recovery_never_authorizes_settlement(env):

    run_crash(
        env,
        "AFTER_COMMIT",
    )

    repo = RenderJobRepository(env[0])

    report = BillingCrashRecovery(repo).inspect()

    assert report["safe_to_settle"] is False
