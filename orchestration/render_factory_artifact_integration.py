"""Verify signed token at point of artifact use; fail-closed production gate."""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

from orchestration.render_trusted_claims_factory import TrustedClaimsFactory


class BindingError(ValueError):
    pass


class FactoryArtifactBinding:
    def __init__(self, database, factory: TrustedClaimsFactory):
        self.database = Path(database)
        self.factory = factory
        with self._db() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS used_artifacts (identity TEXT PRIMARY KEY)"
            )

    def _db(self):
        return sqlite3.connect(self.database, timeout=20)

    def verify(
        self,
        *,
        token,
        run_id,
        run_attempt,
        repository,
        workflow,
        commit,
        artifact_path,
        artifact_sha256,
        now=None,
    ):
        # Do not accept caller-supplied ClaimsIdentity or dictionaries.
        claims = self.factory.authenticate(token, now=now)
        if (
            claims.run_id,
            claims.run_attempt,
            claims.repository,
            claims.workflow,
            claims.commit,
        ) != (run_id, run_attempt, repository, workflow, commit):
            raise BindingError("Signed CI identity mismatch")
        if not isinstance(artifact_sha256, str) or len(artifact_sha256) != 64:
            raise BindingError("Invalid digest")
        raw = Path(artifact_path).read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != artifact_sha256.lower():
            raise BindingError("Artifact digest mismatch")
        identity = hashlib.sha256(
            (
                "|".join(
                    [
                        claims.issuer,
                        repository,
                        workflow,
                        commit,
                        run_id,
                        run_attempt,
                        digest,
                    ]
                )
            ).encode()
        ).hexdigest()
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute(
                    "INSERT INTO used_artifacts(identity) VALUES (?)", (identity,)
                )
            except sqlite3.IntegrityError as exc:
                raise BindingError("Artifact replay") from exc
        return {
            "artifact_verified": True,
            "decision": "NO-GO",
            "production_authorized": False,
        }
