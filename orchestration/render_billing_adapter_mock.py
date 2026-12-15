"""
V3 Mock Billing Adapter.

Offline only.
Stable billing receipts for idempotency tests.
Never authorizes paid settlement.
"""

from __future__ import annotations

from datetime import datetime, timezone

from orchestration.render_job_repository import (
    JobRepositoryError,
)

from orchestration.render_provider_billing_contract import (
    parse_billing_receipt,
)

from orchestration.render_billing_adapter_interface import (
    BillingAdapter,
    BillingAdapterResult,
)


class MockBillingAdapter(BillingAdapter):

    def __init__(self, amount="0.50"):
        self.amount = amount
        self.calls = 0
        self._receipts = {}

    @property
    def adapter_kind(self):
        return "mock"

    def fetch_billing(
        self,
        *,
        job_id,
        attempt_id,
        provider_job_id,
    ):

        identifiers = (
            job_id,
            attempt_id,
            provider_job_id,
        )

        if not all(
            isinstance(value, str) and value.strip()
            for value in identifiers
        ):
            raise JobRepositoryError(
                "Invalid billing identity"
            )

        self.calls += 1

        key = (
            job_id,
            attempt_id,
            provider_job_id,
        )

        # Return the original receipt.
        # Do not generate a new timestamp.
        if key in self._receipts:
            return self._receipts[key]

        now = datetime.now(timezone.utc)

        payload = {
            "provider": "mock",
            "job_id": job_id,
            "attempt_id": attempt_id,
            "provider_job_id": provider_job_id,
            "receipt_id": f"mock-receipt-{attempt_id}",
            "amount": self.amount,
            "currency": "USD",
            "observed_at": now.isoformat(),
            "source": "mock",
        }

        receipt = parse_billing_receipt(payload)

        result = BillingAdapterResult(
            receipt=receipt,
            adapter_name="MockBillingAdapter",
            adapter_kind="mock",
            retrieved_at=now,
            authenticated_transport=False,
        )

        self._receipts[key] = result

        return result
