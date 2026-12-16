"""Local reviewer statement ledger; not cryptographic identity proof."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from orchestration.render_production_readiness import GATES


class ReviewerAttestation:
    def __init__(self, path):
        self.path = Path(path)

    def record(self, *, gate, reviewer, commit, pytest_summary, decision, notes):
        if gate not in GATES or decision not in ("FAIL", "UNVERIFIED", "REVIEWED"):
            raise ValueError("Invalid gate or decision")
        for value in (reviewer, commit, pytest_summary, notes):
            if not isinstance(value, str) or not value.strip():
                raise ValueError("Missing attestation field")
        event = {
            "gate": gate,
            "reviewer": reviewer,
            "commit": commit,
            "pytest_summary": pytest_summary,
            "decision": decision,
            "notes": notes,
            "recorded_at": datetime.now(UTC).isoformat(),
            "production_authorized": False,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
        return event

    def history(self):
        if not self.path.exists():
            return []
        return [
            json.loads(line)
            for line in self.path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
