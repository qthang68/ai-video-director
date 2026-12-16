"""
V3 CI Run Identity & Artifact Binding.

Offline verification boundary.

Never authorizes paid production usage.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path


class ArtifactBindingError(ValueError):
    pass


class CIArtifactBinding:
    def __init__(self, database):

        self.database = Path(database)

        with self._connect() as db:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS
                ci_artifact_bindings (

                    identity TEXT PRIMARY KEY,

                    provider TEXT NOT NULL,

                    run_id TEXT NOT NULL,

                    repository TEXT NOT NULL,

                    workflow TEXT NOT NULL,

                    commit_sha TEXT NOT NULL,

                    artifact_sha256 TEXT NOT NULL,

                    decision TEXT NOT NULL
                        CHECK(decision = 'NO-GO')
                )
                """
            )

    def _connect(self):

        db = sqlite3.connect(
            self.database,
            timeout=20,
        )

        db.row_factory = sqlite3.Row

        return db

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

        if not isinstance(claims, dict):
            raise ArtifactBindingError("Verified claims required")

        # Claims must be supplied by an authenticated
        # OIDC verifier, not decoded directly from JWT.
        expected = {
            "run_id": run_id,
            "repository": repository,
            "workflow": workflow,
            "sha": commit_sha,
        }

        for key, value in expected.items():
            if (
                not isinstance(value, str)
                or not value.strip()
                or claims.get(key) != value
            ):
                raise ArtifactBindingError(f"CI identity mismatch: {key}")

        if provider not in (
            "github-actions",
            "azure-pipelines",
        ):
            raise ArtifactBindingError("Unsupported CI provider")

        if (
            not isinstance(artifact_sha256, str)
            or len(artifact_sha256) != 64
            or any(
                character not in "0123456789abcdefABCDEF"
                for character in artifact_sha256
            )
        ):
            raise ArtifactBindingError("Invalid artifact digest")

        artifact = Path(artifact_path)

        content = artifact.read_bytes()

        digest = hashlib.sha256(content).hexdigest()

        if digest != artifact_sha256.lower():
            raise ArtifactBindingError("Artifact integrity mismatch")

        identity_payload = {
            "provider": provider,
            "run_id": run_id,
            "repository": repository,
            "workflow": workflow,
            "commit_sha": commit_sha,
            "artifact_sha256": digest,
        }

        identity = hashlib.sha256(
            json.dumps(
                identity_payload,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()

        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")

            existing = db.execute(
                """
                SELECT identity
                FROM ci_artifact_bindings
                WHERE identity = ?
                """,
                (identity,),
            ).fetchone()

            if existing is not None:
                raise ArtifactBindingError("CI artifact replay detected")

            db.execute(
                """
                INSERT INTO ci_artifact_bindings
                VALUES (?, ?, ?, ?, ?, ?, ?, 'NO-GO')
                """,
                (
                    identity,
                    provider,
                    run_id,
                    repository,
                    workflow,
                    commit_sha,
                    digest,
                ),
            )

        return {
            "identity": identity,
            "artifact_verified": True,
            "claims_matched": True,
            "decision": "NO-GO",
            "production_authorized": False,
        }
