import hashlib
import hmac
import json

import pytest

from orchestration.render_atomic_checkpoint_recovery import AtomicCheckpointRecovery
from orchestration.render_independent_reconciliation import (
    IndependentReconciliation,
    ReconciliationError,
)


@pytest.fixture
def env(tmp_path):
    ledger = AtomicCheckpointRecovery(
        tmp_path / "ledger.db", tmp_path / "anchor", b"a" * 32
    )
    ledger.bootstrap()
    key = b"b" * 32
    service = IndependentReconciliation(ledger, tmp_path / "reviews.jsonl", key)

    def evidence(changes=None):
        seq, head = ledger._snapshot()
        record = {"commit": "a" * 40, "sequence": seq, "head": head}
        record.update(changes or {})
        path = tmp_path / "evidence.json"
        data = json.dumps(record, sort_keys=True).encode()
        path.write_bytes(data)
        return dict(
            evidence_path=path,
            evidence_sha256=hashlib.sha256(data).hexdigest(),
            evidence_mac=hmac.new(key, data, hashlib.sha256).hexdigest(),
            commit="a" * 40,
            reviewer="reviewer",
            decision="UNVERIFIED",
        )

    return ledger, service, evidence


def test_authenticated_review(env):
    assert env[1].review(**env[2]())["decision"] == "UNVERIFIED"


def test_never_authorizes(env):
    assert env[1].review(**env[2]())["production_authorized"] is False


def test_tamper(env):
    a = env[2]()
    a["evidence_path"].write_text("changed")
    with pytest.raises(ReconciliationError):
        env[1].review(**a)


def test_bad_mac(env):
    a = env[2]()
    a["evidence_mac"] = "0" * 64
    with pytest.raises(ReconciliationError):
        env[1].review(**a)


def test_commit_mismatch(env):
    a = env[2]()
    a["commit"] = "b" * 40
    with pytest.raises(ReconciliationError):
        env[1].review(**a)


def test_checkpoint_mismatch(env):
    a = env[2]({"sequence": 1})
    with pytest.raises(ReconciliationError):
        env[1].review(**a)


def test_reviewer_required(env):
    a = env[2]()
    a["reviewer"] = ""
    with pytest.raises(ReconciliationError):
        env[1].review(**a)


def test_audit_history(env):
    env[1].review(**env[2]())
    assert len(env[1].log.read_text().splitlines()) == 1
