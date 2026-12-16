"""Fail-closed CI provenance boundary and atomic replay ledger. Offline only."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path


class ProvenanceError(ValueError):
    pass


class CIProvenanceReplay:
    def __init__(self, database):
        self.database = Path(database)
        with self._connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS ci_attestation_attempts (
                identity TEXT PRIMARY KEY, provider TEXT NOT NULL, run_id TEXT NOT NULL,
                commit_sha TEXT NOT NULL, artifact_sha256 TEXT NOT NULL,
                decision TEXT NOT NULL CHECK(decision='DENIED'), checked_at TEXT NOT NULL)""")

    def _connect(self):
        db = sqlite3.connect(self.database, timeout=20)
        db.row_factory = sqlite3.Row
        return db

    def verify(
        self,
        *,
        provider,
        run_id,
        commit_sha,
        artifact_path,
        artifact_sha256,
        observed_at,
    ):
        if (
            provider not in ("github-actions", "azure-pipelines")
            or not isinstance(run_id, str)
            or not run_id.strip()
        ):
            raise ProvenanceError("Invalid CI identity")
        if (
            not isinstance(commit_sha, str)
            or len(commit_sha) not in (40, 64)
            or any(c not in "0123456789abcdefABCDEF" for c in commit_sha)
        ):
            raise ProvenanceError("Invalid commit SHA")
        if (
            not isinstance(artifact_sha256, str)
            or len(artifact_sha256) != 64
            or any(c not in "0123456789abcdefABCDEF" for c in artifact_sha256)
        ):
            raise ProvenanceError("Invalid artifact SHA")
        try:
            timestamp = datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
            age = (datetime.now(UTC) - timestamp).total_seconds()
            if timestamp.tzinfo is None or not 0 <= age <= 86400:
                raise ValueError()
        except (ValueError, AttributeError, TypeError):
            raise ProvenanceError("Expired or invalid timestamp")
        data = Path(artifact_path).read_bytes()
        if hashlib.sha256(data).hexdigest() != artifact_sha256.lower():
            raise ProvenanceError("Artifact digest mismatch")
        identity = hashlib.sha256(
            json.dumps(
                [provider, run_id, commit_sha.lower(), artifact_sha256.lower()],
                separators=(",", ":"),
            ).encode()
        ).hexdigest()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute(
                "SELECT 1 FROM ci_attestation_attempts WHERE identity=?", (identity,)
            ).fetchone():
                raise ProvenanceError("Attestation replay detected")
            db.execute(
                "INSERT INTO ci_attestation_attempts VALUES (?,?,?,?,?,?,?)",
                (
                    identity,
                    provider,
                    run_id,
                    commit_sha.lower(),
                    artifact_sha256.lower(),
                    "DENIED",
                    datetime.now(UTC).isoformat(),
                ),
            )
        return {
            "verified": False,
            "decision": "NO-GO",
            "production_authorized": False,
            "reason": "CI issuer, audience and signature not independently verified",
        }
