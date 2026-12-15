"""
V3 Billing Repository Settlement Gate.

Mock billing observations remain untrusted.

No paid settlement authorization.
"""

from __future__ import annotations

from orchestration.render_billing_adapter_mock import (
    MockBillingAdapter,
)
from orchestration.render_billing_repository_integration import (
    BillingRepositoryIntegration,
)
from orchestration.render_job_repository import (
    JobRepositoryError,
)
from orchestration.render_verified_settlement_gate import (
    VerifiedSettlementGate,
)


class BillingRepositoryGate:
    def __init__(self, repo, adapter=None):

        self.repo = repo

        self.adapter = adapter if adapter is not None else MockBillingAdapter()

        self.integration = BillingRepositoryIntegration(
            repo,
            self.adapter,
        )

        self.settlement = VerifiedSettlementGate(repo)

    def observe_and_evaluate(
        self,
        attempt_id,
    ):

        observation = self.integration.observe(attempt_id)

        if observation["trusted"]:
            raise JobRepositoryError("Mock observation cannot be trusted")

        # Fail-closed:
        # Do not call the settlement mutation path.
        # No receipt consumption.

        return {
            "attempt_id": attempt_id,
            "evidence_id": observation["evidence_id"],
            "receipt_id": observation["receipt_id"],
            "trusted": False,
            "settlement_authorized": False,
            "receipt_consumed": False,
            "idempotent": observation["idempotent"],
        }
