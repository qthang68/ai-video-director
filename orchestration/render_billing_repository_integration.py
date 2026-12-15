"""
V3 Billing Adapter Repository Integration.

Security:
- Only MockBillingAdapter is supported.
- Job, Attempt and Provider identities must match.
- Billing evidence is stored as untrusted.
- No settlement or release is performed.
- No paid provider API calls.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import UTC, datetime

from orchestration.render_attempt_repository import (
    RenderAttemptRepository,
)
from orchestration.render_billing_adapter_interface import (
    BillingSecurityBoundary,
)
from orchestration.render_billing_adapter_mock import (
    MockBillingAdapter,
)
from orchestration.render_billing_evidence import (
    BillingEvidence,
)
from orchestration.render_job_repository import (
    JobRepositoryError,
)
from orchestration.render_provider_billing_security import (
    ProviderBillingSecurity,
)


class BillingRepositoryIntegration:
    def __init__(self, repo, adapter):

        if type(adapter) is not MockBillingAdapter:
            raise JobRepositoryError("Only MockBillingAdapter supported")

        self.repo = repo
        self.adapter = adapter

        self.attempts = RenderAttemptRepository(repo)

        self.billing = BillingEvidence(repo)

        self.boundary = BillingSecurityBoundary()

        self.security = ProviderBillingSecurity()

        with repo.connection() as db:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS
                billing_adapter_observations (

                    id INTEGER PRIMARY KEY AUTOINCREMENT,

                    receipt_id TEXT NOT NULL UNIQUE,

                    job_id TEXT NOT NULL,

                    attempt_id TEXT NOT NULL,

                    provider_job_id TEXT NOT NULL,

                    provider TEXT NOT NULL,

                    evidence_id INTEGER NOT NULL UNIQUE,

                    observed_at TEXT NOT NULL,

                    receipt_sha256 TEXT NOT NULL,

                    trusted INTEGER NOT NULL DEFAULT 0
                        CHECK(trusted = 0),

                    created_at TEXT NOT NULL
                )
                """
            )

    def observe(self, attempt_id):

        with self.repo.connection() as db:
            attempt = db.execute(
                """
                SELECT *
                FROM render_attempts_v3
                WHERE attempt_id = ?
                """,
                (attempt_id,),
            ).fetchone()

            if attempt is None:
                raise JobRepositoryError("Unknown render attempt")

            job = db.execute(
                """
                SELECT *
                FROM render_jobs
                WHERE job_id = ?
                """,
                (attempt["job_id"],),
            ).fetchone()

            if job is None:
                raise JobRepositoryError("Unknown render job")

            if job["provider"] != "mock" or attempt["provider"] != "mock":
                raise JobRepositoryError("Mock provider required")

            if not attempt["provider_job_id"]:
                raise JobRepositoryError("Provider Job ID required")

            job_id = attempt["job_id"]

            provider_job_id = attempt["provider_job_id"]

        result = self.adapter.fetch_billing(
            job_id=job_id,
            attempt_id=attempt_id,
            provider_job_id=provider_job_id,
        )

        receipt = result.receipt

        if (
            receipt.job_id != job_id
            or receipt.attempt_id != attempt_id
            or receipt.provider_job_id != provider_job_id
            or receipt.provider != "mock"
        ):
            raise JobRepositoryError("Billing receipt identity mismatch")

        boundary = self.boundary.evaluate(result)

        security = self.security.verify(
            receipt,
            expected_provider="mock",
            expected_job_id=job_id,
            expected_attempt_id=attempt_id,
            expected_provider_job_id=provider_job_id,
        )

        # Mock observations must remain untrusted.
        if boundary["accepted"] or security["verified"] or receipt.authenticated:
            raise JobRepositoryError("Unexpected trusted mock evidence")

        payload = {
            "provider": receipt.provider,
            "job_id": receipt.job_id,
            "attempt_id": receipt.attempt_id,
            "provider_job_id": receipt.provider_job_id,
            "receipt_id": receipt.receipt_id,
            "amount": str(receipt.amount),
            "currency": receipt.currency,
            "observed_at": receipt.observed_at.isoformat(),
            "source": receipt.source,
        }

        serialized = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
        )

        digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()

        # Revalidate identities inside the write transaction.
        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")

            current = db.execute(
                """
                SELECT a.job_id, a.provider,
                       a.provider_job_id, j.provider AS job_provider
                FROM render_attempts_v3 a
                JOIN render_jobs j ON j.job_id = a.job_id
                WHERE a.attempt_id = ?
                """,
                (attempt_id,),
            ).fetchone()

            if (
                current is None
                or current["job_id"] != job_id
                or current["provider"] != "mock"
                or current["job_provider"] != "mock"
                or current["provider_job_id"] != provider_job_id
            ):
                raise JobRepositoryError("Attempt changed during billing observation")

            existing = db.execute(
                """
                SELECT *
                FROM billing_adapter_observations
                WHERE receipt_id = ?
                """,
                (receipt.receipt_id,),
            ).fetchone()

            if existing is not None:
                if (
                    existing["job_id"] != job_id
                    or existing["attempt_id"] != attempt_id
                    or existing["provider_job_id"] != provider_job_id
                    or existing["receipt_sha256"] != digest
                ):
                    raise JobRepositoryError("Conflicting billing receipt")

                return {
                    "evidence_id": existing["evidence_id"],
                    "receipt_id": receipt.receipt_id,
                    "trusted": False,
                    "settlement_authorized": False,
                    "idempotent": True,
                }

            now = datetime.now(UTC).isoformat()

            # Persist the untrusted billing evidence.
            evidence_payload = json.dumps(
                payload,
                sort_keys=True,
                allow_nan=False,
            )

            evidence_material = json.dumps(
                [
                    attempt_id,
                    str(receipt.amount),
                    "mock",
                    now,
                    evidence_payload,
                ]
            )

            evidence_hash = hashlib.sha256(
                evidence_material.encode("utf-8")
            ).hexdigest()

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
                    VALUES (?, ?, ?, ?, ?, ?, 0)
                    """,
                    (
                        attempt_id,
                        str(receipt.amount),
                        "mock",
                        now,
                        evidence_payload,
                        evidence_hash,
                    ),
                )

                evidence_id = cursor.lastrowid

                db.execute(
                    """
                    INSERT INTO billing_adapter_observations (
                        receipt_id,
                        job_id,
                        attempt_id,
                        provider_job_id,
                        provider,
                        evidence_id,
                        observed_at,
                        receipt_sha256,
                        trusted,
                        created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                    """,
                    (
                        receipt.receipt_id,
                        job_id,
                        attempt_id,
                        provider_job_id,
                        "mock",
                        evidence_id,
                        receipt.observed_at.isoformat(),
                        digest,
                        now,
                    ),
                )

            except sqlite3.IntegrityError as exc:
                raise JobRepositoryError("Duplicate billing observation") from exc

            return {
                "evidence_id": evidence_id,
                "receipt_id": receipt.receipt_id,
                "trusted": False,
                "settlement_authorized": False,
                "idempotent": False,
            }

    def history(self, job_id):

        with self.repo.connection() as db:
            rows = db.execute(
                """
                SELECT *
                FROM billing_adapter_observations
                WHERE job_id = ?
                ORDER BY id
                """,
                (job_id,),
            ).fetchall()

        return [dict(row) for row in rows]
