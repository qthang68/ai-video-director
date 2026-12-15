"""
V3 External Hash Checkpoint.

Stores the latest billing audit hash outside SQLite.

Security:
- Fail closed on missing or invalid checkpoint.
- Detects audit chain mismatch and database rollback.
- Never settles or releases costs.
- Never modifies billing evidence.

Important:
A local checkpoint is tamper-evident, not tamper-proof.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from orchestration.render_billing_immutable_ledger import (
    GENESIS_HASH,
    ImmutableBillingLedger,
)
from orchestration.render_job_repository import (
    JobRepositoryError,
)


class ExternalHashCheckpoint:
    def __init__(self, repo, checkpoint_path):

        self.repo = repo

        self.ledger = ImmutableBillingLedger(repo)

        self.path = Path(checkpoint_path)

        if self.path.suffix.lower() != ".json":
            raise JobRepositoryError("Checkpoint must be a JSON file")

    def _head(self):

        history = self.ledger.history()

        if not history:
            return {
                "sequence": 0,
                "event_hash": GENESIS_HASH,
            }

        latest = history[-1]

        return {
            "sequence": latest["sequence"],
            "event_hash": latest["event_hash"],
        }

    def create(self):

        if not self.ledger.verify_chain():
            raise JobRepositoryError("Audit hash chain invalid")

        head = self._head()

        # Prevent silently replacing an existing
        # checkpoint with a conflicting history.
        if self.path.exists():
            previous = self.load()

            if previous["sequence"] > head["sequence"]:
                raise JobRepositoryError("Database rollback detected")

            if previous["sequence"] == head["sequence"]:
                if previous["event_hash"] != head["event_hash"]:
                    raise JobRepositoryError("Checkpoint hash mismatch")

            else:
                history = self.ledger.history()

                anchor = (
                    history[previous["sequence"] - 1]
                    if previous["sequence"] > 0
                    else None
                )

                expected_hash = anchor["event_hash"] if anchor else GENESIS_HASH

                if expected_hash != previous["event_hash"]:
                    raise JobRepositoryError("Checkpoint history mismatch")

        payload = {
            "version": 1,
            "sequence": head["sequence"],
            "event_hash": head["event_hash"],
        }

        self.path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        fd, temporary = tempfile.mkstemp(
            prefix=".billing_checkpoint_",
            suffix=".tmp",
            dir=self.path.parent,
        )

        try:
            with os.fdopen(
                fd,
                "w",
                encoding="utf-8",
            ) as stream:
                json.dump(
                    payload,
                    stream,
                    sort_keys=True,
                )

                stream.flush()
                os.fsync(stream.fileno())

            os.replace(
                temporary,
                self.path,
            )

        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

        return payload

    def load(self):

        if not self.path.exists():
            raise JobRepositoryError("External checkpoint missing")

        try:
            with self.path.open(
                "r",
                encoding="utf-8",
            ) as stream:
                payload = json.load(stream)

        except (OSError, ValueError) as exc:
            raise JobRepositoryError("Invalid external checkpoint") from exc

        if (
            not isinstance(payload, dict)
            or payload.get("version") != 1
            or type(payload.get("sequence")) is not int
            or payload["sequence"] < 0
            or not isinstance(
                payload.get("event_hash"),
                str,
            )
            or len(payload["event_hash"]) != 64
        ):
            raise JobRepositoryError("Invalid checkpoint structure")

        return payload

    def verify(self):

        if not self.ledger.verify_chain():
            return {
                "verified": False,
                "safe_to_settle": False,
                "reason": "Audit chain invalid",
            }

        try:
            checkpoint = self.load()

        except JobRepositoryError as exc:
            return {
                "verified": False,
                "safe_to_settle": False,
                "reason": str(exc),
            }

        head = self._head()

        if checkpoint["sequence"] > head["sequence"]:
            return {
                "verified": False,
                "safe_to_settle": False,
                "reason": "Database rollback detected",
            }

        if checkpoint["sequence"] == head["sequence"]:
            if checkpoint["event_hash"] != head["event_hash"]:
                return {
                    "verified": False,
                    "safe_to_settle": False,
                    "reason": "Checkpoint hash mismatch",
                }

        else:
            history = self.ledger.history()

            anchor = (
                history[checkpoint["sequence"] - 1]
                if checkpoint["sequence"] > 0
                else None
            )

            expected_hash = anchor["event_hash"] if anchor else GENESIS_HASH

            if expected_hash != checkpoint["event_hash"]:
                return {
                    "verified": False,
                    "safe_to_settle": False,
                    "reason": "Checkpoint history mismatch",
                }

        return {
            "verified": True,
            "safe_to_settle": False,
            "reason": None,
        }
