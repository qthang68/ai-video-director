"""Fail-closed, evidence-based production readiness audit. No provider calls."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

GATES = (
    "worker_fencing",
    "cost_guard",
    "provider_billing",
    "retry_safety",
    "audit_integrity",
    "checkpoint_recovery",
    "monitoring",
    "kill_switch",
)


@dataclass(frozen=True)
class GateEvidence:
    gate: str
    verified: bool
    source: str
    detail: str


def evaluate(evidence=()):
    """Evidence must come from independently reviewed checks, not existence tests."""
    supplied = {}
    for item in evidence:
        if not isinstance(item, GateEvidence) or item.gate not in GATES:
            raise ValueError("Unknown or malformed gate evidence")
        if item.gate in supplied:
            raise ValueError("Duplicate gate evidence")
        supplied[item.gate] = item
    gates = {}
    for name in GATES:
        item = supplied.get(name)
        valid = bool(
            item
            and item.verified is True
            and item.source.strip()
            and item.detail.strip()
        )
        gates[name] = {
            "status": "PASS" if valid else "UNVERIFIED",
            "source": item.source if item else None,
            "detail": item.detail if item else "Evidence not supplied",
        }
    ready = all(row["status"] == "PASS" for row in gates.values())
    return {
        "decision": "GO" if ready else "NO-GO",
        "gates": gates,
        "evaluated_at": datetime.now(UTC).isoformat(),
        "note": "GO is an evidence checklist result, not permission to enable paid APIs.",
    }


def save_report(report, path):
    destination = Path(path)
    if destination.exists():
        raise FileExistsError("Audit report already exists")
    destination.write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return destination
