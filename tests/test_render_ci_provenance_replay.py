import hashlib
from datetime import UTC, datetime, timedelta

import pytest

from orchestration.render_ci_provenance_replay import (
    CIProvenanceReplay,
    ProvenanceError,
)


@pytest.fixture
def env(tmp_path):
    p = tmp_path / "artifact.json"
    p.write_text('{"passed":601}')
    svc = CIProvenanceReplay(tmp_path / "ci.sqlite3")
    args = dict(
        provider="github-actions",
        run_id="123",
        commit_sha="a" * 40,
        artifact_path=p,
        artifact_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
        observed_at=datetime.now(UTC).isoformat(),
    )
    return svc, args


def test_fail_closed(env):
    assert env[0].verify(**env[1])["decision"] == "NO-GO"


def test_replay_denied(env):
    env[0].verify(**env[1])
    with pytest.raises(ProvenanceError, match="replay"):
        env[0].verify(**env[1])


def test_persistent_replay(env):
    env[0].verify(**env[1])
    again = CIProvenanceReplay(env[0].database)
    with pytest.raises(ProvenanceError):
        again.verify(**env[1])


def test_tamper_denied(env):
    env[1]["artifact_path"].write_text("changed")
    with pytest.raises(ProvenanceError):
        env[0].verify(**env[1])


def test_expired_denied(env):
    env[1]["observed_at"] = (datetime.now(UTC) - timedelta(days=2)).isoformat()
    with pytest.raises(ProvenanceError):
        env[0].verify(**env[1])


def test_future_denied(env):
    env[1]["observed_at"] = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    with pytest.raises(ProvenanceError):
        env[0].verify(**env[1])


def test_unknown_provider(env):
    env[1]["provider"] = "untrusted"
    with pytest.raises(ProvenanceError):
        env[0].verify(**env[1])


def test_never_authorizes_paid_use(env):
    assert env[0].verify(**env[1])["production_authorized"] is False
