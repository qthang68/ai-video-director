"""
V3 Billing Integrity Audit Tests.

SQLite tmp_path only.
Mock provider only.
No paid API calls.
"""

import pytest

from orchestration.render_attempt_repository import (
    RenderAttemptRepository,
)
from orchestration.render_billing_integrity_audit import (
    BillingIntegrityAudit,
)
from orchestration.render_billing_multiprocess import (
    MultiProcessBilling,
)
from orchestration.render_job_repository import (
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

    attempts = RenderAttemptRepository(repo)

    attempt_id = attempts.create(job_id)

    attempts.bind_remote(
        attempt_id,
        "remote-001",
    )

    billing = MultiProcessBilling(repo)

    result = billing.record(
        receipt_id="receipt-001",
        job_id=job_id,
        attempt_id=attempt_id,
        provider_job_id="remote-001",
        amount="0.50",
    )

    audit = BillingIntegrityAudit(repo)

    return (
        repo,
        job_id,
        attempt_id,
        result["evidence_id"],
        audit,
    )


def test_clean_evidence_no_issues(env):

    report = env[4].inspect()

    assert report["issue_count"] == 0
    assert report["requires_review"] is False


def test_tampered_hash_detected(env):

    with env[0].connection() as db:
        db.execute(
            """
            UPDATE billing_evidence_v3

            SET amount = '0.99'

            WHERE id = ?
            """,
            (env[3],),
        )

    report = env[4].inspect()

    assert report["requires_review"]

    assert any(issue["type"] == "HASH_MISMATCH" for issue in report["issues"])


def test_amount_mismatch_detected(env):

    with env[0].connection() as db:
        db.execute(
            """
            UPDATE billing_receipt_identity_v3

            SET amount = '0.75'

            WHERE evidence_id = ?
            """,
            (env[3],),
        )

    report = env[4].inspect()

    assert any(issue["type"] == "AMOUNT_MISMATCH" for issue in report["issues"])


def test_orphan_evidence_detected(env):

    with env[0].connection() as db:
        db.execute(
            """
            DELETE FROM billing_receipt_identity_v3

            WHERE evidence_id = ?
            """,
            (env[3],),
        )

    report = env[4].inspect()

    assert any(issue["type"] == "ORPHAN_EVIDENCE" for issue in report["issues"])


def test_review_audit_persisted(env):

    with env[0].connection() as db:
        db.execute(
            """
            UPDATE billing_evidence_v3

            SET amount = '0.99'

            WHERE id = ?
            """,
            (env[3],),
        )

    env[4].record_review()

    history = env[4].history()

    assert len(history) >= 1

    assert history[0]["status"] == "OPEN"


def test_review_idempotent(env):

    with env[0].connection() as db:
        db.execute(
            """
            UPDATE billing_evidence_v3

            SET amount = '0.99'

            WHERE id = ?
            """,
            (env[3],),
        )

    env[4].record_review()

    first_count = len(env[4].history())

    env[4].record_review()

    second_count = len(env[4].history())

    assert first_count == second_count


def test_never_authorizes_settlement(env):

    report = env[4].inspect()

    assert report["safe_to_settle"] is False


def test_reopen_preserves_audit(env):

    with env[0].connection() as db:
        db.execute(
            """
            UPDATE billing_evidence_v3

            SET amount = '0.99'

            WHERE id = ?
            """,
            (env[3],),
        )

    env[4].record_review()

    reopened = RenderJobRepository(env[0].database)

    audit = BillingIntegrityAudit(reopened)

    assert len(audit.history()) >= 1
