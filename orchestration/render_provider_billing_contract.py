"""
V3 Provider Billing Contract.

Strict validation for provider billing observations.

Validation does not establish provider authenticity.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from orchestration.render_cost_guard import money
from orchestration.render_job_repository import JobRepositoryError


@dataclass(frozen=True)
class ProviderBillingReceipt:
    provider: str
    job_id: str
    attempt_id: str
    provider_job_id: str
    receipt_id: str
    amount: Decimal
    currency: str
    observed_at: datetime
    source: str
    authenticated: bool = False


def validate_identifier(value, field):

    if not isinstance(value, str) or not value.strip() or len(value) > 256:
        raise JobRepositoryError(f"Invalid {field}")

    return value


def parse_billing_receipt(payload: dict):

    if not isinstance(payload, dict):
        raise JobRepositoryError("Billing payload must be a dictionary")

    required = {
        "provider",
        "job_id",
        "attempt_id",
        "provider_job_id",
        "receipt_id",
        "amount",
        "currency",
        "observed_at",
        "source",
    }

    if set(payload) != required:
        raise JobRepositoryError("Invalid billing contract fields")

    identifiers = {}

    for field in (
        "provider",
        "job_id",
        "attempt_id",
        "provider_job_id",
        "receipt_id",
        "source",
    ):
        identifiers[field] = validate_identifier(
            payload[field],
            field,
        )

    if payload["currency"] != "USD":
        raise JobRepositoryError("Unsupported billing currency")

    amount = money(payload["amount"])

    try:
        observed_at = datetime.fromisoformat(payload["observed_at"])
    except (ValueError, TypeError) as exc:
        raise JobRepositoryError("Invalid billing timestamp") from exc

    if observed_at.tzinfo is None:
        raise JobRepositoryError("Timezone-aware timestamp required")

    return ProviderBillingReceipt(
        **identifiers,
        amount=amount,
        currency="USD",
        observed_at=observed_at,
        authenticated=False,
    )
