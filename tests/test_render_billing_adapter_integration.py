"""
V3 Billing Adapter Integration Tests.

Offline tests only.

No Gemini/Veo API calls.
"""

from dataclasses import replace
from decimal import Decimal

import pytest

from orchestration.render_billing_adapter_interface import (
    BillingSecurityBoundary,
)
from orchestration.render_billing_adapter_mock import (
    MockBillingAdapter,
)
from orchestration.render_job_repository import (
    JobRepositoryError,
)


@pytest.fixture
def adapter():

    return MockBillingAdapter(amount="0.50")


@pytest.fixture
def result(adapter):

    return adapter.fetch_billing(
        job_id="job-001",
        attempt_id="attempt-001",
        provider_job_id="remote-001",
    )


def test_mock_adapter_contract(result):

    assert result.adapter_kind == "mock"

    assert result.receipt.provider == "mock"

    assert result.receipt.amount == Decimal("0.50")


def test_mock_adapter_never_authenticated(result):

    assert result.authenticated_transport is False

    assert result.receipt.authenticated is False


def test_mock_adapter_denied_by_boundary(result):

    boundary = BillingSecurityBoundary()

    decision = boundary.evaluate(result)

    assert decision["accepted"] is False

    assert decision["settlement_authorized"] is False


def test_attempt_identity_preserved(result):

    assert result.receipt.attempt_id == "attempt-001"


def test_provider_job_identity_preserved(result):

    assert result.receipt.provider_job_id == "remote-001"


def test_invalid_identity_rejected(adapter):

    with pytest.raises(JobRepositoryError):
        adapter.fetch_billing(
            job_id="",
            attempt_id="attempt-001",
            provider_job_id="remote-001",
        )


def test_forged_production_kind_denied(result):

    forged = replace(
        result,
        adapter_kind="production",
        authenticated_transport=True,
    )

    boundary = BillingSecurityBoundary()

    decision = boundary.evaluate(forged)

    assert decision["accepted"] is False

    assert decision["settlement_authorized"] is False


def test_mock_adapter_no_network_requirement(adapter):

    assert adapter.calls == 0

    adapter.fetch_billing(
        job_id="job-001",
        attempt_id="attempt-001",
        provider_job_id="remote-001",
    )

    assert adapter.calls == 1

    assert adapter.adapter_kind == "mock"
