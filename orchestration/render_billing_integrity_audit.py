"""
V3 Billing Evidence Integrity & Recovery Audit.

Fail-closed recovery inspection.

No automatic settlement.
No reservation release.
No provider calls.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime

from orchestration.render_billing_crash_recovery import (
    BillingCrashRecovery,
)


class BillingIntegrityAudit:
    def __init__(self, repo):

        self.repo = repo

        self.recovery = BillingCrashRecovery(repo)

        with repo.connection() as db:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS
                billing_integrity_audit (

                    id INTEGER PRIMARY KEY AUTOINCREMENT,

                    issue_key TEXT NOT NULL UNIQUE,

                    issue_type TEXT NOT NULL,

                    evidence_id INTEGER,

                    detail TEXT NOT NULL,

                    status TEXT NOT NULL DEFAULT 'OPEN'
                        CHECK(status IN ('OPEN', 'RESOLVED')),

                    detected_at TEXT NOT NULL,

                    resolved_at TEXT
                )
                """
            )

    @staticmethod
    def _hash_evidence(row):

        material = json.dumps(
            [
                row["attempt_id"],
                row["amount"],
                row["source"],
                row["observed_at"],
                row["payload_json"],
            ]
        )

        return hashlib.sha256(material.encode("utf-8")).hexdigest()

    def inspect(self):

        report = self.recovery.inspect()

        issues = []

        for evidence_id in report["orphan_evidence"]:
            issues.append(
                {
                    "type": "ORPHAN_EVIDENCE",
                    "evidence_id": evidence_id,
                }
            )

        for evidence_id in report["missing_evidence"]:
            issues.append(
                {
                    "type": "MISSING_EVIDENCE",
                    "evidence_id": evidence_id,
                }
            )

        for evidence_id in report["integrity_failures"]:
            issues.append(
                {
                    "type": "EVIDENCE_INTEGRITY_FAILURE",
                    "evidence_id": evidence_id,
                }
            )

        with self.repo.connection() as db:
            identities = db.execute(
                """
                SELECT *

                FROM billing_receipt_identity_v3
                """
            ).fetchall()

            evidence_rows = db.execute(
                """
                SELECT *

                FROM billing_evidence_v3
                """
            ).fetchall()

        evidence_map = {row["id"]: row for row in evidence_rows}

        for identity in identities:
            evidence = evidence_map.get(identity["evidence_id"])

            if evidence is None:
                continue

            if identity["attempt_id"] != evidence["attempt_id"]:
                issues.append(
                    {
                        "type": "ATTEMPT_ID_MISMATCH",
                        "evidence_id": evidence["id"],
                    }
                )

            if identity["amount"] != evidence["amount"]:
                issues.append(
                    {
                        "type": "AMOUNT_MISMATCH",
                        "evidence_id": evidence["id"],
                    }
                )

            digest = self._hash_evidence(evidence)

            if digest != evidence["sha256"]:
                issues.append(
                    {
                        "type": "HASH_MISMATCH",
                        "evidence_id": evidence["id"],
                    }
                )

        unique = {
            (
                issue["type"],
                issue["evidence_id"],
            ): issue
            for issue in issues
        }

        issues = list(unique.values())

        return {
            "issues": issues,
            "issue_count": len(issues),
            "requires_review": bool(issues),
            "safe_to_settle": False,
        }

    def record_review(self):

        report = self.inspect()

        now = datetime.now(UTC).isoformat()

        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")

            for issue in report["issues"]:
                issue_key = f"{issue['type']}:{issue['evidence_id']}"

                db.execute(
                    """
                    INSERT INTO billing_integrity_audit (

                        issue_key,
                        issue_type,
                        evidence_id,
                        detail,
                        status,
                        detected_at

                    )

                    VALUES (?, ?, ?, ?, 'OPEN', ?)

                    ON CONFLICT(issue_key)
                    DO UPDATE SET
                        status = 'OPEN',
                        resolved_at = NULL
                    """,
                    (
                        issue_key,
                        issue["type"],
                        issue["evidence_id"],
                        json.dumps(
                            issue,
                            sort_keys=True,
                        ),
                        now,
                    ),
                )

        return report

    def history(self):

        with self.repo.connection() as db:
            rows = db.execute(
                """
                SELECT *

                FROM billing_integrity_audit

                ORDER BY id
                """
            ).fetchall()

        return [dict(row) for row in rows]
