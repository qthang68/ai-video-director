import pytest

from orchestration.render_evidence_verifier import EvidenceVerifier
from orchestration.render_gate_evidence_collector import EvidenceCollector
from orchestration.render_reviewer_attestation import ReviewerAttestation


def test_no_go(tmp_path):
    assert EvidenceVerifier(tmp_path).verify({"gates": {}})["decision"] == "NO-GO"


def test_hash_match(tmp_path):
    (tmp_path / "x.py").write_text("a=1")
    report = EvidenceCollector(tmp_path).collect({"cost_guard": ["x.py"]})
    assert (
        EvidenceVerifier(tmp_path).verify(report)["gates"]["cost_guard"]["integrity"]
        == "MATCH"
    )


def test_hash_tamper(tmp_path):
    p = tmp_path / "x.py"
    p.write_text("a=1")
    report = EvidenceCollector(tmp_path).collect({"cost_guard": ["x.py"]})
    p.write_text("a=2")
    assert (
        "sha256 mismatch"
        in EvidenceVerifier(tmp_path).verify(report)["gates"]["cost_guard"]["issues"]
    )


def test_path_escape(tmp_path):
    report = {"gates": {"cost_guard": {"files": [{"path": "../outside"}]}}}
    assert (
        "path escape"
        in EvidenceVerifier(tmp_path).verify(report)["gates"]["cost_guard"]["issues"]
    )


def test_attestation_persists(tmp_path):
    a = ReviewerAttestation(tmp_path / "review.jsonl")
    a.record(
        gate="cost_guard",
        reviewer="reviewer",
        commit="abc",
        pytest_summary="577 passed",
        decision="REVIEWED",
        notes="manual review",
    )
    assert len(a.history()) == 1


def test_invalid_gate(tmp_path):
    with pytest.raises(ValueError):
        ReviewerAttestation(tmp_path / "r").record(
            gate="other",
            reviewer="x",
            commit="a",
            pytest_summary="x",
            decision="REVIEWED",
            notes="x",
        )


def test_missing_reviewer(tmp_path):
    with pytest.raises(ValueError):
        ReviewerAttestation(tmp_path / "r").record(
            gate="cost_guard",
            reviewer="",
            commit="a",
            pytest_summary="x",
            decision="REVIEWED",
            notes="x",
        )


def test_attestation_never_authorizes(tmp_path):
    event = ReviewerAttestation(tmp_path / "r").record(
        gate="cost_guard",
        reviewer="x",
        commit="a",
        pytest_summary="x",
        decision="REVIEWED",
        notes="x",
    )
    assert event["production_authorized"] is False
