"""Offline verification of production gate file snapshots; never authorizes paid use."""

from __future__ import annotations

import hashlib
from pathlib import Path

from orchestration.render_production_readiness import GATES


class EvidenceVerifier:
    def __init__(self, root):
        self.root = Path(root).resolve()

    def verify(self, report):
        if not isinstance(report, dict) or not isinstance(report.get("gates"), dict):
            raise ValueError("Invalid evidence report")
        result = {}
        for gate in GATES:
            entry = report["gates"].get(gate)
            issues = []
            if not isinstance(entry, dict):
                issues.append("gate missing")
                files = []
            else:
                files = entry.get("files", [])
            if not isinstance(files, list):
                issues.append("invalid files")
                files = []
            for item in files:
                if not isinstance(item, dict) or not isinstance(item.get("path"), str):
                    issues.append("invalid file entry")
                    continue
                path = (self.root / item["path"]).resolve()
                if not path.is_relative_to(self.root):
                    issues.append("path escape")
                    continue
                if not path.is_file():
                    issues.append("file missing")
                    continue
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                if item.get("sha256") != digest:
                    issues.append("sha256 mismatch")
            result[gate] = {
                "integrity": "MATCH" if not issues and files else "UNVERIFIED",
                "issues": issues,
            }
        return {"decision": "NO-GO", "gates": result, "settlement_authorized": False}
