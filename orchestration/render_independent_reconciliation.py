"""Fail-closed independent checkpoint review; does not rewrite anchors."""

import hashlib
import hmac
import json
from datetime import UTC, datetime
from pathlib import Path

from orchestration.render_atomic_checkpoint_recovery import AtomicCheckpointRecovery


class ReconciliationError(ValueError):
    pass


class IndependentReconciliation:
    def __init__(
        self, ledger: AtomicCheckpointRecovery, review_log, verification_key: bytes
    ):
        if len(verification_key) < 32:
            raise ReconciliationError("Key too short")
        self.ledger = ledger
        self.log = Path(review_log)
        self.key = verification_key

    def review(
        self,
        *,
        evidence_path,
        evidence_sha256,
        evidence_mac,
        commit,
        reviewer,
        decision,
    ):
        if decision not in ("APPROVED", "REJECTED", "UNVERIFIED") or not all(
            isinstance(x, str) and x.strip() for x in (commit, reviewer)
        ):
            raise ReconciliationError("Invalid review metadata")
        data = Path(evidence_path).read_bytes()
        if hashlib.sha256(data).hexdigest() != evidence_sha256:
            raise ReconciliationError("Evidence digest mismatch")
        expected = hmac.new(self.key, data, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, evidence_mac):
            raise ReconciliationError("Independent evidence authentication failed")
        record = json.loads(data)
        if record.get("commit") != commit:
            raise ReconciliationError("Commit mismatch")
        seq, head = self.ledger._snapshot()
        if record.get("sequence") != seq or record.get("head") != head:
            raise ReconciliationError("Checkpoint evidence mismatch")
        status = self.ledger.inspect_recovery()["status"]
        event = {
            "reviewer": reviewer,
            "commit": commit,
            "decision": decision,
            "checkpoint_status": status,
            "recorded_at": datetime.now(UTC).isoformat(),
            "production_authorized": False,
        }
        with self.log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event, sort_keys=True) + "\n")
        return event
