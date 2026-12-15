import pytest

from orchestration.render_attempt_repository import RenderAttemptRepository
from orchestration.render_billing_evidence import BillingEvidence
from orchestration.render_cost_guard import RenderCostGuard
from orchestration.render_job_repository import RenderJobRepository
from orchestration.render_verified_billing_settlement import VerifiedBillingSettlement


@pytest.fixture
def env(tmp_path):
    repo = RenderJobRepository(tmp_path / "jobs.sqlite3")
    jid = repo.create_job(
        project_id="p", scene_id="s", provider="mock", model="test", request={}
    )["job_id"]
    cost = RenderCostGuard(repo)
    cost.set_limits(
        "p", project_budget="5.00", daily_budget="5.00", per_job_budget="2.00"
    )
    cost.reserve(jid, "1.00", confirmed=True)
    aid = RenderAttemptRepository(repo).create(jid)
    eid = BillingEvidence(repo).record_mock(aid, "0.50", {"mock": True})["id"]
    return repo, jid, aid, eid, VerifiedBillingSettlement(repo)


def test_mock_evidence_denied(env):
    assert not env[4].settle(env[1], env[2], env[3], "0.50")["authorized"]


def test_no_settlement_mutation(env):
    env[4].settle(env[1], env[2], env[3], "0.50")
    with env[0].connection() as db:
        row = db.execute(
            "SELECT state,actual FROM cost_reservations WHERE job_id=?", (env[1],)
        ).fetchone()
        assert row["state"] == "RESERVED" and row["actual"] is None


def test_wrong_attempt_denied(env):
    assert not env[4].settle(env[1], "wrong", env[3], "0.50")["authorized"]


def test_missing_evidence_denied(env):
    assert not env[4].settle(env[1], env[2], 999, "0.50")["authorized"]


def test_overrun_denied(env):
    assert not env[4].settle(env[1], env[2], env[3], "2.00")["authorized"]


def test_invalid_amount_rejected(env):
    with pytest.raises(Exception):
        env[4].settle(env[1], env[2], env[3], "-1")


def test_denial_audited(env):
    env[4].settle(env[1], env[2], env[3], "0.50")
    with env[0].connection() as db:
        assert (
            db.execute(
                "SELECT decision FROM verified_billing_settlement_audit"
            ).fetchone()["decision"]
            == "DENIED"
        )


def test_repeated_requests_never_settle(env):
    for _ in range(2):
        assert not env[4].settle(env[1], env[2], env[3], "0.50")["settled"]
