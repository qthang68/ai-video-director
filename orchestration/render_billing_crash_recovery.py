"""
V3 Billing Evidence Crash Recovery.

Read-only recovery inspection.

Security:
- Never automatically settles costs.
- Never releases reservations.
- Never deletes orphan evidence.
- Never requeues render jobs.
"""

from __future__ import annotations

import hashlib
import json

from orchestration.render_billing_evidence import BillingEvidence
from orchestration.render_billing_multiprocess import MultiProcessBilling


class BillingCrashRecovery:
    def __init__(self, repo):
        self.repo = repo

        BillingEvidence(repo)
        MultiProcessBilling(repo)

    def inspect(self):
        """
        Inspect billing evidence and receipt identity.

        This operation is read-only.
        """

        with self.repo.connection() as db:
            evidence_rows = db.execute(
                """
                SELECT *
                FROM billing_evidence_v3
                ORDER BY id
                """
            ).fetchall()

            identity_rows = db.execute(
                """
                SELECT *
                FROM billing_receipt_identity_v3
                ORDER BY receipt_id
                """
            ).fetchall()

        identities = {row["evidence_id"]: dict(row) for row in identity_rows}

        orphan_evidence = []
        integrity_failures = []

        for evidence in evidence_rows:
            evidence_id = evidence["id"]

            identity = identities.get(evidence_id)

            if identity is None:
                orphan_evidence.append(evidence_id)
                continue

            try:
                material = json.dumps(
                    [
                        evidence["attempt_id"],
                        evidence["amount"],
                        evidence["source"],
                        evidence["observed_at"],
                        evidence["payload_json"],
                    ]
                )

                digest = hashlib.sha256(material.encode("utf-8")).hexdigest()

                if digest != evidence["sha256"]:
                    integrity_failures.append(evidence_id)

                if evidence["attempt_id"] != identity["attempt_id"]:
                    integrity_failures.append(evidence_id)

            except (TypeError, ValueError):
                integrity_failures.append(evidence_id)

        referenced = set(identities)

        evidence_ids = {row["id"] for row in evidence_rows}

        missing_evidence = sorted(referenced - evidence_ids)

        return {
            "evidence_count": len(evidence_rows),
            "identity_count": len(identity_rows),
            "orphan_evidence": sorted(orphan_evidence),
            "missing_evidence": missing_evidence,
            "integrity_failures": sorted(set(integrity_failures)),
            "safe_to_settle": False,
            "requires_review": bool(
                orphan_evidence or missing_evidence or integrity_failures
            ),
        }
