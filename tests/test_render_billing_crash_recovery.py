"""
V3 Billing Crash Recovery Tests.

Uses isolated SQLite databases.

No paid provider API calls.
"""

import subprocess
import sys
import time

import pytest

from orchestration.render_attempt_repository import (
    RenderAttemptRepository,
)
from orchestration.render_billing_crash_recovery import (
    BillingCrashRecovery,
)
from orchestration.render_billing_evidence import (
    BillingEvidence,
)
from orchestration.render_billing_multiprocess import (
    MultiProcessBilling,
)
from orchestration.render_job_repository import RenderJobRepository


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

    billing = MultiProcessBilling(repo)

    return database, repo, job_id, attempt_id, billing


def record(env):

    return env[4].record(
        receipt_id="receipt-001",
        job_id=env[2],
        attempt_id=env[3],
        provider_job_id="remote-001",
        amount="0.50",
    )


def test_clean_billing_has_no_orphans(env):

    record(env)

    report = BillingCrashRecovery(env[1]).inspect()

    assert report["orphan_evidence"] == []
    assert report["missing_evidence"] == []
    assert report["integrity_failures"] == []


def test_orphan_evidence_detected(env):

    BillingEvidence(env[1]).record_mock(
        env[3],
        "0.50",
        {"source": "mock"},
    )

    report = BillingCrashRecovery(env[1]).inspect()

    assert len(report["orphan_evidence"]) == 1
    assert report["requires_review"] is True


def test_missing_evidence_detected(env):

    result = record(env)

    with env[1].connection() as db:
        db.execute(
            """
            DELETE FROM billing_evidence_v3
            WHERE id = ?
            """,
            (result["evidence_id"],),
        )

    report = BillingCrashRecovery(env[1]).inspect()

    assert result["evidence_id"] in report["missing_evidence"]


def test_tampered_evidence_detected(env):

    result = record(env)

    with env[1].connection() as db:
        db.execute(
            """
            UPDATE billing_evidence_v3
            SET amount = '0.99'
            WHERE id = ?
            """,
            (result["evidence_id"],),
        )

    report = BillingCrashRecovery(env[1]).inspect()

    assert result["evidence_id"] in report["integrity_failures"]


def test_recovery_never_authorizes_settlement(env):

    record(env)

    report = BillingCrashRecovery(env[1]).inspect()

    assert report["safe_to_settle"] is False


def test_reopen_preserves_identity(env):

    record(env)

    reopened = RenderJobRepository(env[0])

    report = BillingCrashRecovery(reopened).inspect()

    assert report["evidence_count"] == 1
    assert report["identity_count"] == 1


CHILD = """
import sqlite3
import sys
import time

from pathlib import Path

db = sqlite3.connect(
    sys.argv[1],
    isolation_level=None,
)

db.execute("BEGIN IMMEDIATE")

db.execute(
    "INSERT INTO crash_probe VALUES ('evidence')"
)

if sys.argv[3] == "commit":
    db.execute("COMMIT")

Path(sys.argv[2]).write_text("ready")

while True:
    time.sleep(1)
"""


def run_crash(database, tmp_path, mode):

    ready = tmp_path / f"{mode}.ready"

    process = subprocess.Popen(
        [
            sys.executable,
            "-c",
            CHILD,
            str(database),
            str(ready),
            mode,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )

    try:
        deadline = time.monotonic() + 15

        while (
            not ready.exists()
            and process.poll() is None
            and time.monotonic() < deadline
        ):
            time.sleep(0.05)

        assert ready.exists()

    finally:
        if process.poll() is None:
            process.kill()

        process.communicate(timeout=5)


def test_crash_before_commit_rolls_back(env, tmp_path):

    with env[1].connection() as db:
        db.execute(
            """
            CREATE TABLE crash_probe (
                label TEXT UNIQUE
            )
            """
        )

    run_crash(
        env[0],
        tmp_path,
        "open",
    )

    with env[1].connection() as db:
        count = db.execute("SELECT COUNT(*) FROM crash_probe").fetchone()[0]

    assert count == 0


def test_crash_after_commit_persists(env, tmp_path):

    with env[1].connection() as db:
        db.execute(
            """
            CREATE TABLE crash_probe (
                label TEXT UNIQUE
            )
            """
        )

    run_crash(
        env[0],
        tmp_path,
        "commit",
    )

    with env[1].connection() as db:
        count = db.execute("SELECT COUNT(*) FROM crash_probe").fetchone()[0]

    assert count == 1
