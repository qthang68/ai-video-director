import json
import sqlite3

import pytest

from orchestration.render_replay_ledger_integrity import (
    LedgerIntegrityError,
    ReplayLedgerIntegrity,
)


@pytest.fixture
def env(tmp_path):
    ledger = ReplayLedgerIntegrity(
        tmp_path / "replay.db", tmp_path / "external.anchor", b"k" * 32
    )
    ledger.bootstrap()
    return ledger


def test_empty_verified(env):
    assert env.inspect()["verified"]


def test_append(env):
    env.append("one")
    assert env.inspect()["sequence"] == 1


def test_chain_two(env):
    env.append("one")
    env.append("two")
    assert env.inspect()["sequence"] == 2


def test_modify_detected(env):
    env.append("one")
    with sqlite3.connect(env.database) as db:
        db.execute("UPDATE replay_audit SET identity='evil'")
    with pytest.raises(LedgerIntegrityError):
        env.inspect()


def test_delete_detected(env):
    env.append("one")
    with sqlite3.connect(env.database) as db:
        db.execute("DELETE FROM replay_audit")
    with pytest.raises(LedgerIntegrityError):
        env.inspect()


def test_anchor_tamper(env):
    env.append("one")
    record = json.loads(env.anchor.read_text())
    record["seq"] = 0
    env.anchor.write_text(json.dumps(record))
    with pytest.raises(LedgerIntegrityError):
        env.inspect()


def test_anchor_missing(env):
    env.anchor.unlink()
    with pytest.raises(LedgerIntegrityError):
        env.inspect()


def test_no_paid_authorization(env):
    assert env.inspect()["production_authorized"] is False
