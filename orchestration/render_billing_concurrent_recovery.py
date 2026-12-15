"""
V3 Concurrent Billing Recovery Audit.

Multiple workers can inspect the same billing issue.

Audit deduplication uses SQLite transactions.

No settlement or release.
"""

from __future__ import annotations

from orchestration.render_billing_immutable_ledger import (
    ImmutableBillingLedger,
)
from orchestration.render_billing_integrity_audit import (
    BillingIntegrityAudit,
)


class ConcurrentBillingRecovery:
    def __init__(self, repo):

        self.repo = repo

        self.integrity = BillingIntegrityAudit(repo)

        self.ledger = ImmutableBillingLedger(repo)

    def inspect_and_record(self):

        report = self.integrity.inspect()

        recorded = []

        for issue in report["issues"]:
            event_key = f"billing-recovery:{issue['type']}:{issue['evidence_id']}"

            result = self.ledger.append(
                event_key=event_key,
                event_type="BILLING_RECOVERY_ISSUE",
                payload={
                    "issue_type": issue["type"],
                    "evidence_id": issue["evidence_id"],
                },
            )

            recorded.append(result)

        return {
            "issue_count": report["issue_count"],
            "recorded_events": recorded,
            "requires_review": report["requires_review"],
            "safe_to_settle": False,
            "chain_valid": self.ledger.verify_chain(),
        }
