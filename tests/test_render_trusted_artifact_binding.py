import hashlib

import pytest

from orchestration.render_ci_artifact_binding import ArtifactBindingError
from orchestration.render_trusted_artifact_binding import TrustedArtifactBinding
from orchestration.render_trusted_claims import _SECRET, ClaimsError, VerifiedClaims


@pytest.fixture
def env(tmp_path):
    path = tmp_path / "artifact.json"
    path.write_text("{}")
    args = dict(
        provider="github-actions",
        run_id="run1",
        repository="org/repo",
        workflow="release",
        commit_sha="a" * 40,
        artifact_path=path,
        artifact_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
    )
    trusted = VerifiedClaims(
        _SECRET,
        args["repository"],
        args["workflow"],
        args["commit_sha"],
        args["run_id"],
    )
    return TrustedArtifactBinding(tmp_path / "binding.sqlite3"), trusted, args, tmp_path


def test_verified_binding(env):
    b, c, a, _ = env
    assert b.verify(claims=c, **a)["artifact_verified"]


def test_reject_dictionary(env):
    b, c, a, _ = env
    with pytest.raises(ClaimsError):
        b.verify(claims=vars(c), **a)


def test_reject_missing_claims(env):
    b, c, a, _ = env
    with pytest.raises(ClaimsError):
        b.verify(claims=None, **a)


def test_run_mismatch(env):
    b, c, a, _ = env
    a["run_id"] = "other"
    with pytest.raises(ArtifactBindingError):
        b.verify(claims=c, **a)


def test_repository_mismatch(env):
    b, c, a, _ = env
    a["repository"] = "other"
    with pytest.raises(ArtifactBindingError):
        b.verify(claims=c, **a)


def test_commit_mismatch(env):
    b, c, a, _ = env
    a["commit_sha"] = "b" * 40
    with pytest.raises(ArtifactBindingError):
        b.verify(claims=c, **a)


def test_tamper(env):
    b, c, a, _ = env
    a["artifact_path"].write_text("changed")
    with pytest.raises(ArtifactBindingError):
        b.verify(claims=c, **a)


def test_replay_restart(env):
    b, c, a, root = env
    b.verify(claims=c, **a)
    with pytest.raises(ArtifactBindingError):
        TrustedArtifactBinding(root / "binding.sqlite3").verify(claims=c, **a)
