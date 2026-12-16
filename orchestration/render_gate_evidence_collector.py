"""Offline, fail-closed evidence collection for eight production gates."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from orchestration.render_production_readiness import GATES


class EvidenceCollector:
    def __init__(self, project_root):
        self.root = Path(project_root).resolve()

    def collect(self, paths_by_gate):
        if not isinstance(paths_by_gate, dict) or set(paths_by_gate) - set(GATES):
            raise ValueError("Unknown gate or invalid mapping")
        result = {}
        for gate in GATES:
            files = []
            for name in paths_by_gate.get(gate, []):
                candidate = (self.root / name).resolve()
                if not candidate.is_relative_to(self.root):
                    raise ValueError("Path escapes project root")
                if not candidate.is_file():
                    files.append({"path": str(name), "status": "MISSING"})
                    continue
                content = candidate.read_bytes()
                files.append(
                    {
                        "path": str(candidate.relative_to(self.root)),
                        "sha256": hashlib.sha256(content).hexdigest(),
                        "bytes": len(content),
                        "status": "COLLECTED",
                    }
                )
            result[gate] = {
                "status": "UNVERIFIED",
                "files": files,
                "reason": "File hashes do not establish control effectiveness",
            }
        return {
            "decision": "NO-GO",
            "collected_at": datetime.now(UTC).isoformat(),
            "gates": result,
            "paid_provider_enabled": False,
        }


def write_evidence(report, path):
    destination = Path(path)
    with destination.open("x", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    return destination
