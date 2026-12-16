"""
V3 CI Artifact Binding Tests.

Windows compatible.
SQLite tmp_path only.
No paid provider calls.
"""

import hashlib

import pytest

from orchestration.render_ci_artifact_binding import (
    ArtifactBindingError,
    CIArtifactBinding,
)


@pytest.fixture
def env(tmp_path):

    artifact = tmp_path / "pytest.json"

    artifact.write_text(
        '{"passed": 641}',
        encoding="utf-8",
    )

    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()

    database = tmp_path / "bindings.sqlite3"

    binding = CIArtifactBinding(database)

    claims = {
        "run_id": "run-001",
        "repository": "org/ai-video-director",
        "workflow": "release",
        "sha": "a" * 40,
    }

    args = {
        "claims": claims,
        "provider": "github-actions",
        "run_id": "run-001",
        "repository": "org/ai-video-director",
        "workflow": "release",
        "commit_sha": "a" * 40,
        "artifact_path": artifact,
        "artifact_sha256": digest,
    }

    return database, binding, args


def test_valid_artifact_binding(env):

    result = env[1].verify(**env[2])

    assert result["artifact_verified"] is True
    assert result["claims_matched"] is True


def test_run_id_mismatch_rejected(env):

    env[2]["run_id"] = "run-002"

    with pytest.raises(ArtifactBindingError):
        env[1].verify(**env[2])


def test_repository_mismatch_rejected(env):

    env[2]["repository"] = "other/repository"

    with pytest.raises(ArtifactBindingError):
        env[1].verify(**env[2])


def test_commit_mismatch_rejected(env):

    env[2]["commit_sha"] = "b" * 40

    with pytest.raises(ArtifactBindingError):
        env[1].verify(**env[2])


def test_artifact_tampering_rejected(env):

    env[2]["artifact_path"].write_text(
        "tampered",
        encoding="utf-8",
    )

    with pytest.raises(ArtifactBindingError):
        env[1].verify(**env[2])


def test_cross_run_replay_rejected(env):

    env[1].verify(**env[2])

    with pytest.raises(
        ArtifactBindingError,
        match="replay",
    ):
        env[1].verify(**env[2])


def test_restart_preserves_replay_protection(env):

    env[1].verify(**env[2])

    reopened = CIArtifactBinding(env[0])

    with pytest.raises(ArtifactBindingError):
        reopened.verify(**env[2])


def test_binding_never_authorizes_production(env):

    result = env[1].verify(**env[2])

    assert result["decision"] == "NO-GO"
    assert result["production_authorized"] is False
