"""
V3 Checkpoint Recovery Reconciliation.

Read-only reconciliation of SQLite audit state
and external JSON checkpoint.

No automatic repair.
No settlement authorization.
No provider API calls.
"""

from __future__ import annotations

from orchestration.render_checkpoint_monotonic import (
    MonotonicCheckpoint,
)
from orchestration.render_job_repository import (
    JobRepositoryError,
)


class CheckpointReconciliation:
    def __init__(self, repo, checkpoint_path):
        self.repo = repo

        self.checkpoint = MonotonicCheckpoint(
            repo,
            checkpoint_path,
        )

    def inspect(self):
        """
        Inspect checkpoint consistency.

        Never modifies checkpoint or audit events.
        """

        verification = self.checkpoint.verify()

        if not self.checkpoint.ledger.verify_chain():
            return self._report(
                "CHAIN_INVALID",
                "SQLite audit hash chain invalid",
            )

        try:
            checkpoint = self.checkpoint._load()

        except JobRepositoryError:
            return self._report(
                "CHECKPOINT_INVALID",
                "External checkpoint invalid",
            )

        if checkpoint is None:
            return self._report(
                "CHECKPOINT_MISSING",
                "External checkpoint missing",
            )

        with self.repo.connection() as db:
            head = self.checkpoint._head(db)

            state = db.execute(
                """
                SELECT sequence, event_hash
                FROM checkpoint_monotonic_state
                WHERE checkpoint_path = ?
                """,
                (str(self.checkpoint.path.resolve()),),
            ).fetchone()

            checkpoint_sequence = checkpoint["sequence"]
            head_sequence = head["sequence"]

            anchor = self.checkpoint._anchor(
                db,
                checkpoint_sequence,
            )

            if checkpoint_sequence > head_sequence:
                return self._report(
                    "DATABASE_ROLLBACK",
                    "Checkpoint ahead of SQLite audit chain",
                )

            if anchor != checkpoint["event_hash"]:
                return self._report(
                    "CHECKPOINT_HASH_MISMATCH",
                    "Checkpoint does not match audit history",
                )

            if state is not None:
                state_sequence = state["sequence"]

                state_anchor = self.checkpoint._anchor(
                    db,
                    state_sequence,
                )

                if state_anchor != state["event_hash"]:
                    return self._report(
                        "MONOTONIC_STATE_INVALID",
                        "SQLite monotonic state mismatch",
                    )

                if checkpoint_sequence < state_sequence:
                    return self._report(
                        "CHECKPOINT_ROLLBACK",
                        "External checkpoint is older than monotonic state",
                    )

                if checkpoint_sequence > state_sequence:
                    return self._report(
                        "CHECKPOINT_AHEAD_OF_STATE",
                        "Checkpoint replacement may have preceded SQLite COMMIT",
                    )

            if checkpoint_sequence < head_sequence:
                return self._report(
                    "CHECKPOINT_BEHIND_CHAIN",
                    "Audit chain has newer committed events",
                )

        if not verification["verified"]:
            return self._report(
                "VERIFICATION_FAILED",
                verification["reason"],
            )

        return self._report(
            "CONSISTENT",
            None,
        )

    @staticmethod
    def _report(status, reason):

        return {
            "status": status,
            "reason": reason,
            "consistent": status == "CONSISTENT",
            "requires_review": status != "CONSISTENT",
            "safe_to_settle": False,
            "automatic_repair": False,
        }
