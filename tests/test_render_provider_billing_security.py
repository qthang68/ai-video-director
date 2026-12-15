from datetime import UTC, datetime, timedelta

import pytest

from orchestration.render_job_repository import JobRepositoryError
from orchestration.render_provider_billing_contract import (
    parse_billing_receipt,
)
from orchestration.render_provider_billing_security import (
    ProviderBillingSecurity,
)


@pytest.fixture
def payload():

    return {
        "provider": "mock",
        "job_id": "job-001",
        "attempt_id": "attempt-001",
        "provider_job_id": "remote-001",
        "receipt_id": "receipt-001",
        "amount": "0.50",
        "currency": "USD",
        "observed_at": datetime.now(UTC).isoformat(),
        "source": "mock",
    }


def verify(payload, **overrides):

    receipt = parse_billing_receipt(payload)

    expected = {
        "expected_provider": "mock",
        "expected_job_id": "job-001",
        "expected_attempt_id": "attempt-001",
        "expected_provider_job_id": "remote-001",
    }

    expected.update(overrides)

    return ProviderBillingSecurity().verify(
        receipt,
        **expected,
    )


def test_valid_contract_remains_untrusted(payload):

    result = verify(payload)

    assert result["verified"] is False
    assert result["settlement_authorized"] is False


def test_provider_mismatch_rejected(payload):

    result = verify(
        payload,
        expected_provider="other",
    )

    assert "Provider mismatch" in result["reasons"]


def test_attempt_mismatch_rejected(payload):

    result = verify(
        payload,
        expected_attempt_id="wrong",
    )

    assert "Attempt ID mismatch" in result["reasons"]


def test_remote_job_mismatch_rejected(payload):

    result = verify(
        payload,
        expected_provider_job_id="wrong",
    )

    assert "Provider Job ID mismatch" in result["reasons"]


def test_expired_evidence_rejected(payload):

    payload["observed_at"] = (datetime.now(UTC) - timedelta(hours=1)).isoformat()

    result = verify(payload)

    assert "Billing evidence expired" in result["reasons"]


def test_future_timestamp_rejected(payload):

    payload["observed_at"] = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()

    result = verify(payload)

    assert any("future" in reason for reason in result["reasons"])


def test_forged_authentication_rejected(payload):

    payload["authenticated"] = True

    with pytest.raises(JobRepositoryError):
        parse_billing_receipt(payload)


def test_invalid_currency_rejected(payload):

    payload["currency"] = "EUR"

    with pytest.raises(JobRepositoryError):
        parse_billing_receipt(payload)
