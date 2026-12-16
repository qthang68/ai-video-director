import json

import pytest

from orchestration.render_gate_evidence_collector import (
    EvidenceCollector,
    write_evidence,
)
from orchestration.render_production_readiness import GATES


def test_all_eight_gates(tmp_path):
    assert set(EvidenceCollector(tmp_path).collect({})["gates"]) == set(GATES)


def test_no_go_by_default(tmp_path):
    assert EvidenceCollector(tmp_path).collect({})["decision"] == "NO-GO"


def test_file_hash(tmp_path):
    (tmp_path / "a.py").write_text("print(1)")
    entry = EvidenceCollector(tmp_path).collect({"worker_fencing": ["a.py"]})["gates"][
        "worker_fencing"
    ]["files"][0]
    assert len(entry["sha256"]) == 64


def test_missing_file_unverified(tmp_path):
    report = EvidenceCollector(tmp_path).collect({"cost_guard": ["missing.py"]})
    assert report["gates"]["cost_guard"]["files"][0]["status"] == "MISSING"


def test_traversal_rejected(tmp_path):
    with pytest.raises(ValueError):
        EvidenceCollector(tmp_path).collect({"cost_guard": ["../outside"]})


def test_unknown_gate_rejected(tmp_path):
    with pytest.raises(ValueError):
        EvidenceCollector(tmp_path).collect({"unknown": []})


def test_never_enables_paid_provider(tmp_path):
    assert EvidenceCollector(tmp_path).collect({})["paid_provider_enabled"] is False


def test_report_write_once(tmp_path):
    target = tmp_path / "report.json"
    report = EvidenceCollector(tmp_path).collect({})
    write_evidence(report, target)
    assert json.loads(target.read_text())["decision"] == "NO-GO"
    with pytest.raises(FileExistsError):
        write_evidence(report, target)
