import hashlib
import json
from datetime import UTC, datetime, timedelta

import pytest

from orchestration.render_ci_attestation import (
    CIAttestationError,
    CIAttestationVerifier,
)


@pytest.fixture
def evidence(tmp_path):
    commit = "a" * 40
    p = tmp_path / "result.json"
    p.write_text(json.dumps({"commit": commit}))
    return {
        "report_path": p,
        "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
        "commit": commit,
        "run_id": "123",
        "provider": "github-actions",
        "observed_at": datetime.now(UTC).isoformat(),
    }


def test_untrusted_ci_never_authorizes(evidence):
    assert CIAttestationVerifier().verify(**evidence)["decision"] == "NO-GO"


def test_stale(evidence):
    evidence["observed_at"] = (datetime.now(UTC) - timedelta(days=2)).isoformat()
    assert (
        "stale or future evidence"
        in CIAttestationVerifier().verify(**evidence)["reasons"]
    )


def test_future(evidence):
    evidence["observed_at"] = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    assert (
        "stale or future evidence"
        in CIAttestationVerifier().verify(**evidence)["reasons"]
    )


def test_tamper(evidence):
    evidence["report_path"].write_text("{}")
    assert (
        "artifact hash mismatch"
        in CIAttestationVerifier().verify(**evidence)["reasons"]
    )


def test_wrong_commit(evidence):
    evidence["commit"] = "b" * 40
    assert "commit mismatch" in CIAttestationVerifier().verify(**evidence)["reasons"]


def test_unknown_provider(evidence):
    evidence["provider"] = "self-declared"
    assert (
        "unknown CI provider" in CIAttestationVerifier().verify(**evidence)["reasons"]
    )


def test_missing_run_id(evidence):
    evidence["run_id"] = ""
    assert (
        "missing CI run identity"
        in CIAttestationVerifier().verify(**evidence)["reasons"]
    )


def test_invalid_freshness_limit():
    with pytest.raises(CIAttestationError):
        CIAttestationVerifier(0)
