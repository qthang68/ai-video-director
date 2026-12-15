import pytest

from orchestration.render_attempt_repository import RenderAttemptRepository
from orchestration.render_billing_evidence import BillingEvidence
from orchestration.render_billing_verification import BillingVerifier
from orchestration.render_cost_guard import RenderCostGuard
from orchestration.render_job_repository import RenderJobRepository


@pytest.fixture
def env(tmp_path):
    repo = RenderJobRepository(tmp_path / "jobs.sqlite3")
    j = repo.create_job(
        project_id="p", scene_id="s", provider="mock", model="test", request={}
    )["job_id"]
    attempts = RenderAttemptRepository(repo)
    aid = attempts.create(j)
    attempts.bind_remote(aid, "remote-1")
    eid = BillingEvidence(repo).record_mock(aid, "0.50", {"remote": "remote-1"})["id"]
    return repo, aid, eid, BillingVerifier(repo)


def test_mock_never_verified(env):
    assert not env[3].verify(env[2], env[1])["verified"]


def test_mock_never_authorizes_settlement(env):
    assert not env[3].verify(env[2], env[1])["settlement_authorized"]


def test_wrong_attempt_denied(env):
    assert not env[3].verify(env[2], "wrong")["verified"]


def test_missing_evidence_denied(env):
    assert not env[3].verify(999, env[1])["verified"]


def test_tampered_hash_denied(env):
    with env[0].connection() as db:
        db.execute("UPDATE billing_evidence_v3 SET amount='0.99' WHERE id=?", (env[2],))
    assert "hash mismatch" in env[3].verify(env[2], env[1])["reason"]


def test_stale_evidence_denied(env):
    with env[0].connection() as db:
        db.execute(
            "UPDATE billing_evidence_v3 SET observed_at='2020-01-01T00:00:00+00:00' WHERE id=?",
            (env[2],),
        )
    assert "stale" in env[3].verify(env[2], env[1])["reason"]


def test_audit_persists(env):
    env[3].verify(env[2], env[1])
    with env[0].connection() as db:
        assert (
            db.execute("SELECT COUNT(*) FROM billing_verification_audit").fetchone()[0]
            == 1
        )


def test_reservation_unmodified(env):
    repo, attempt_id, evidence_id, verifier = env

    # Initialize Cost Guard schema
    RenderCostGuard(repo)

    with repo.connection() as db:
        before = db.execute("SELECT COUNT(*) FROM cost_reservations").fetchone()[0]

    verifier.verify(evidence_id, attempt_id)

    with repo.connection() as db:
        after = db.execute("SELECT COUNT(*) FROM cost_reservations").fetchone()[0]

    assert before == after == 0
