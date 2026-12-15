"""
V3 Billing Adapter Interface & Security Boundary.

Security principles:
- Mock adapters are never trusted for paid settlement.
- Adapter identity is not proof of provider authentication.
- No production billing adapter is enabled.
- Fail closed by default.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from orchestration.render_job_repository import (
    JobRepositoryError,
)
from orchestration.render_provider_billing_contract import (
    ProviderBillingReceipt,
)


@dataclass(frozen=True)
class BillingAdapterResult:
    receipt: ProviderBillingReceipt

    adapter_name: str

    adapter_kind: str

    retrieved_at: datetime

    authenticated_transport: bool = False


class BillingAdapter(ABC):
    @property
    @abstractmethod
    def adapter_kind(self) -> str:
        pass

    @abstractmethod
    def fetch_billing(
        self,
        *,
        job_id: str,
        attempt_id: str,
        provider_job_id: str,
    ) -> BillingAdapterResult:
        pass


class BillingSecurityBoundary:
    def __init__(self):

        # No production adapters are registered.
        self.production_enabled = False

    def evaluate(
        self,
        result: BillingAdapterResult,
    ):

        if not isinstance(
            result,
            BillingAdapterResult,
        ):
            raise JobRepositoryError("Invalid billing adapter result")

        if not isinstance(
            result.receipt,
            ProviderBillingReceipt,
        ):
            raise JobRepositoryError("Invalid billing receipt")

        reasons = []

        if result.adapter_kind != "production":
            reasons.append("Non-production billing adapter")

        if not result.authenticated_transport:
            reasons.append("Billing transport not authenticated")

        if not self.production_enabled:
            reasons.append("Production billing adapter disabled")

        # Adapter-provided flags cannot establish trust.
        reasons.append("Independent provider billing verification unavailable")

        return {
            "accepted": False,
            "settlement_authorized": False,
            "reasons": reasons,
        }
