"""Strict adapter from verified claims to CI artifact binding. No paid authorization."""

from __future__ import annotations

from orchestration.render_ci_artifact_binding import (
    ArtifactBindingError,
    CIArtifactBinding,
)
from orchestration.render_trusted_claims import require_verified_claims


class TrustedArtifactBinding:
    def __init__(self, database):
        self.binding = CIArtifactBinding(database)

    def verify(
        self,
        *,
        claims,
        provider,
        run_id,
        repository,
        workflow,
        commit_sha,
        artifact_path,
        artifact_sha256,
    ):
        trusted = require_verified_claims(claims)
        if (trusted.run_id, trusted.repository, trusted.workflow, trusted.commit) != (
            run_id,
            repository,
            workflow,
            commit_sha,
        ):
            raise ArtifactBindingError("Verified claims mismatch")
        result = self.binding.verify(
            claims={
                "run_id": trusted.run_id,
                "repository": trusted.repository,
                "workflow": trusted.workflow,
                "sha": trusted.commit,
            },
            provider=provider,
            run_id=run_id,
            repository=repository,
            workflow=workflow,
            commit_sha=commit_sha,
            artifact_path=artifact_path,
            artifact_sha256=artifact_sha256,
        )
        result["production_authorized"] = False
        return result
