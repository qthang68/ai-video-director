"""Test-only billing adapter. Never marks external provider evidence trusted."""

from dataclasses import dataclass
from decimal import Decimal

from orchestration.render_cost_guard import money


@dataclass(frozen=True)
class MockBillingReceipt:
    attempt_id: str
    provider_job_id: str
    amount: Decimal
    source: str = "mock"


class MockTrustedBillingAdapter:
    def receipt(self, attempt_id, provider_job_id, amount):
        if not attempt_id or not provider_job_id:
            raise ValueError("Attempt and remote identifiers required")
        return MockBillingReceipt(attempt_id, provider_job_id, money(amount))
