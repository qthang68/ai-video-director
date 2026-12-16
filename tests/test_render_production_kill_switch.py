import pytest
from orchestration.render_production_kill_switch import (
    ProductionBlocked,
    ProductionKillSwitch,
)


@pytest.fixture
def gate(tmp_path):
    return ProductionKillSwitch(tmp_path / "kill.sqlite3")


def blocked(gate, **kwargs):
    with pytest.raises(ProductionBlocked):
        gate.authorize(provider="veo", **kwargs)


def test_default_block(gate):
    blocked(gate)


def test_gemini_block(gate):
    with pytest.raises(ProductionBlocked):
        gate.authorize(provider="gemini")


def test_missing_evidence(gate):
    blocked(gate, evidence=None)


def test_inconsistent_checkpoint(gate):
    blocked(gate, checkpoint={"status": "CHECKPOINT_BEHIND_CHAIN"})


def test_invalid_attestation(gate):
    blocked(gate, attestation={"verified": False})


def test_budget_overrun(gate):
    blocked(gate, budget={"remaining": -1})


def test_restart_persistence(gate):
    blocked(ProductionKillSwitch(gate.database))


def test_no_worker_bypass(gate):
    invoked = []
    with pytest.raises(ProductionBlocked):
        gate.call("veo", lambda: invoked.append(True))
    assert not invoked
