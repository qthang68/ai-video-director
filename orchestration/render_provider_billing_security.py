"""
V3 Provider Billing Security.

Offline verification boundary.

No network calls.
No paid settlement authorization.
"""

from __future__ import annotations

from datetime import UTC, datetime

from orchestration.render_job_repository import JobRepositoryError
from orchestration.render_provider_billing_contract import (
    ProviderBillingReceipt,
)


class ProviderBillingSecurity:
    def __init__(self, max_age_seconds=300):

        if type(max_age_seconds) is not int or not 1 <= max_age_seconds <= 86400:
            raise JobRepositoryError("Invalid evidence freshness limit")

        self.max_age_seconds = max_age_seconds

    def verify(
        self,
        receipt: ProviderBillingReceipt,
        *,
        expected_provider: str,
        expected_job_id: str,
        expected_attempt_id: str,
        expected_provider_job_id: str,
        now=None,
    ):

        reasons = []

        if not isinstance(
            receipt,
            ProviderBillingReceipt,
        ):
            raise JobRepositoryError("Invalid billing receipt type")

        if receipt.provider != expected_provider:
            reasons.append("Provider mismatch")

        if receipt.job_id != expected_job_id:
            reasons.append("Job ID mismatch")

        if receipt.attempt_id != expected_attempt_id:
            reasons.append("Attempt ID mismatch")

        if receipt.provider_job_id != expected_provider_job_id:
            reasons.append("Provider Job ID mismatch")

        current = now or datetime.now(UTC)

        if current.tzinfo is None:
            raise JobRepositoryError("Timezone-aware current time required")

        age = (current - receipt.observed_at).total_seconds()

        if age < 0:
            reasons.append("Evidence timestamp is in the future")

        elif age > self.max_age_seconds:
            reasons.append("Billing evidence expired")

        if not receipt.authenticated:
            reasons.append("Provider billing source not authenticated")

        # No authenticated production adapter exists.
        reasons.append("Trusted provider billing adapter unavailable")

        return {
            "verified": False,
            "settlement_authorized": False,
            "reasons": reasons,
        }
