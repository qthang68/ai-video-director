import sqlite3

import pytest

from orchestration.render_reconciliation_audit import AuditError, ReconciliationAudit


@pytest.fixture
def audit(tmp_path):
    a = ReconciliationAudit(tmp_path / "audit.db", tmp_path / "anchor.json", b"k" * 32)
    a.bootstrap()
    return a


def args(id="d1"):
    return dict(
        decision_id=id,
        reviewer="reviewer",
        commit_sha="a" * 40,
        evidence_sha="b" * 64,
        decision="UNVERIFIED",
    )


def test_chain(audit):
    audit.record(**args())
    assert audit.inspect()["verified"]


def test_modify(audit):
    audit.record(**args())
    with sqlite3.connect(audit.database) as db:
        db.execute("UPDATE decisions SET reviewer='other'")
    with pytest.raises(AuditError):
        audit.inspect()


def test_delete(audit):
    audit.record(**args())
    with sqlite3.connect(audit.database) as db:
        db.execute("DELETE FROM decisions")
    with pytest.raises(AuditError):
        audit.inspect()


def test_replay(audit):
    audit.record(**args())
    with pytest.raises(AuditError):
        audit.record(**args())


def test_reviewer_binding(audit):
    audit.record(**args())
    with sqlite3.connect(audit.database) as db:
        assert db.execute("SELECT reviewer FROM decisions").fetchone()[0] == "reviewer"


def test_commit_binding(audit):
    audit.record(**args())
    with sqlite3.connect(audit.database) as db:
        assert db.execute("SELECT commit_sha FROM decisions").fetchone()[0] == "a" * 40


def test_restart(audit):
    audit.record(**args())
    again = ReconciliationAudit(audit.database, audit.anchor, b"k" * 32)
    with pytest.raises(AuditError):
        again.record(**args())


def test_fail_closed(audit):
    assert audit.record(**args())["production_authorized"] is False
