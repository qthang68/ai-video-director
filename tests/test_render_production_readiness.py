import json

import pytest

from orchestration.render_production_readiness import (
    GATES,
    GateEvidence,
    evaluate,
    save_report,
)


def test_missing_evidence_is_no_go():
    assert evaluate()["decision"] == "NO-GO"


def test_eight_gates_present():
    assert set(evaluate()["gates"]) == set(GATES)


def test_partial_evidence_is_no_go():
    assert (
        evaluate([GateEvidence("worker_fencing", True, "review-1", "checked")])[
            "decision"
        ]
        == "NO-GO"
    )


def test_false_evidence_rejected():
    assert (
        evaluate([GateEvidence("cost_guard", False, "review-2", "failed")])["gates"][
            "cost_guard"
        ]["status"]
        == "UNVERIFIED"
    )


def test_blank_source_not_verified():
    assert (
        evaluate([GateEvidence("cost_guard", True, "", "checked")])["decision"]
        == "NO-GO"
    )


def test_unknown_gate_rejected():
    with pytest.raises(ValueError):
        evaluate([GateEvidence("unknown", True, "x", "y")])


def test_duplicate_gate_rejected():
    item = GateEvidence("worker_fencing", True, "review", "checked")
    with pytest.raises(ValueError):
        evaluate([item, item])


def test_report_persistence_no_overwrite(tmp_path):
    path = tmp_path / "readiness.json"
    save_report(evaluate(), path)
    assert json.loads(path.read_text(encoding="utf-8"))["decision"] == "NO-GO"
    with pytest.raises(FileExistsError):
        save_report(evaluate(), path)
