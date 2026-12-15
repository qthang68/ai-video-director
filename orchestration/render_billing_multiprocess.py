"""
V3 Multi-Process Billing Idempotency.

SQLite-backed receipt identity and deduplication.

Mock-only.
No paid provider calls.
No settlement authorization.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import UTC, datetime

from orchestration.render_attempt_repository import (
    RenderAttemptRepository,
)
from orchestration.render_billing_evidence import (
    BillingEvidence,
)
from orchestration.render_cost_guard import money
from orchestration.render_job_repository import (
    JobRepositoryError,
)


def _billing_crash_injection(point):
    """
    Test-only crash injection.

    Must never be enabled in production.
    """

    if os.environ.get("AIVIDEO_BILLING_CRASH_ENABLED") != "1":
        return

    if os.environ.get("AIVIDEO_BILLING_CRASH_PROVIDER") != "mock":
        return

    if os.environ.get("AIVIDEO_BILLING_CRASH_POINT") != point:
        return

    os._exit(92)


class MultiProcessBilling:
    def __init__(self, repo):

        self.repo = repo

        RenderAttemptRepository(repo)
        BillingEvidence(repo)

        with repo.connection() as db:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS
                billing_receipt_identity_v3 (

                    receipt_id TEXT PRIMARY KEY,

                    job_id TEXT NOT NULL,

                    attempt_id TEXT NOT NULL,

                    provider TEXT NOT NULL,

                    provider_job_id TEXT NOT NULL,

                    amount TEXT NOT NULL,

                    payload_sha256 TEXT NOT NULL,

                    evidence_id INTEGER NOT NULL UNIQUE,

                    created_at TEXT NOT NULL
                )
                """
            )

            db.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS
                ux_billing_attempt_v3

                ON billing_receipt_identity_v3(
                    attempt_id
                )
                """
            )

    def record(
        self,
        *,
        receipt_id,
        job_id,
        attempt_id,
        provider_job_id,
        amount,
    ):

        if not isinstance(receipt_id, str) or not receipt_id.strip():
            raise JobRepositoryError("Receipt ID required")

        amount = money(amount)

        payload = {
            "receipt_id": receipt_id,
            "job_id": job_id,
            "attempt_id": attempt_id,
            "provider_job_id": provider_job_id,
            "amount": str(amount),
        }

        serialized = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
        )

        digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()

        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")

            attempt = db.execute(
                """
                SELECT a.*, j.provider AS job_provider

                FROM render_attempts_v3 a

                JOIN render_jobs j
                  ON j.job_id = a.job_id

                WHERE a.attempt_id = ?
                """,
                (attempt_id,),
            ).fetchone()

            if (
                attempt is None
                or attempt["job_id"] != job_id
                or attempt["provider"] != "mock"
                or attempt["job_provider"] != "mock"
                or attempt["provider_job_id"] != provider_job_id
            ):
                raise JobRepositoryError("Billing identity mismatch")

            existing = db.execute(
                """
                SELECT *

                FROM billing_receipt_identity_v3

                WHERE receipt_id = ?
                   OR attempt_id = ?
                """,
                (
                    receipt_id,
                    attempt_id,
                ),
            ).fetchone()

            if existing:
                if (
                    existing["receipt_id"] != receipt_id
                    or existing["job_id"] != job_id
                    or existing["attempt_id"] != attempt_id
                    or existing["provider_job_id"] != provider_job_id
                    or existing["payload_sha256"] != digest
                ):
                    raise JobRepositoryError("Conflicting billing receipt")

                return {
                    "receipt_id": receipt_id,
                    "evidence_id": existing["evidence_id"],
                    "idempotent": True,
                    "trusted": False,
                }

            now = datetime.now(UTC).isoformat()

            evidence_payload = json.dumps(
                payload,
                sort_keys=True,
                allow_nan=False,
            )

            material = json.dumps(
                [
                    attempt_id,
                    str(amount),
                    "mock",
                    now,
                    evidence_payload,
                ]
            )

            evidence_hash = hashlib.sha256(material.encode("utf-8")).hexdigest()

            try:
                cursor = db.execute(
                    """
                    INSERT INTO billing_evidence_v3 (

                        attempt_id,
                        amount,
                        source,
                        observed_at,
                        payload_json,
                        sha256,
                        authenticated

                    )

                    VALUES (?, ?, 'mock', ?, ?, ?, 0)
                    """,
                    (
                        attempt_id,
                        str(amount),
                        now,
                        evidence_payload,
                        evidence_hash,
                    ),
                )

                evidence_id = cursor.lastrowid

                _billing_crash_injection("AFTER_EVIDENCE_INSERT")

                db.execute(
                    """
                    INSERT INTO billing_receipt_identity_v3 (

                        receipt_id,
                        job_id,
                        attempt_id,
                        provider,
                        provider_job_id,
                        amount,
                        payload_sha256,
                        evidence_id,
                        created_at

                    )

                    VALUES (?, ?, ?, 'mock', ?, ?, ?, ?, ?)
                    """,
                    (
                        receipt_id,
                        job_id,
                        attempt_id,
                        provider_job_id,
                        str(amount),
                        digest,
                        evidence_id,
                        now,
                    ),
                )

                _billing_crash_injection("AFTER_IDENTITY_INSERT")

            except sqlite3.IntegrityError as exc:
                raise JobRepositoryError("Duplicate billing identity") from exc

        # The repository context manager commits here.

        _billing_crash_injection("AFTER_COMMIT")
        return {
            "receipt_id": receipt_id,
            "evidence_id": evidence_id,
            "idempotent": False,
            "trusted": False,
        }

    def history(self, job_id):

        with self.repo.connection() as db:
            rows = db.execute(
                """
                SELECT *

                FROM billing_receipt_identity_v3

                WHERE job_id = ?

                ORDER BY created_at
                """,
                (job_id,),
            ).fetchall()

        return [dict(row) for row in rows]
