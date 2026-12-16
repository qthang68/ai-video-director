"""Read-only Git and pytest JSON evidence verification. Always NO-GO."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path


class EvidenceError(ValueError):
    pass


def _git(root, *args):
    p = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    if p.returncode:
        raise EvidenceError("Git verification failed: " + p.stderr.strip())
    return p.stdout.strip()


def verify_git(root, commit):
    root = Path(root).resolve()
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-fA-F]{40,64}", commit):
        raise EvidenceError("Full Git commit hash required")
    top = Path(_git(root, "rev-parse", "--show-toplevel")).resolve()
    if top != root:
        raise EvidenceError("Expected repository root")
    actual = _git(root, "rev-parse", "--verify", commit + "^{commit}")
    if actual.lower() != commit.lower():
        raise EvidenceError("Commit hash mismatch")
    if _git(root, "rev-parse", "HEAD").lower() != actual.lower():
        raise EvidenceError("Commit is not HEAD")
    if _git(root, "status", "--porcelain"):
        raise EvidenceError("Working tree not clean")
    return {"commit": actual, "verified": True, "production_authorized": False}


def verify_pytest_json(path, expected_sha256, expected_commit):
    path = Path(path)
    if not re.fullmatch(r"[0-9a-fA-F]{64}", str(expected_sha256)):
        raise EvidenceError("Invalid SHA-256")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_sha256.lower():
        raise EvidenceError("Pytest evidence digest mismatch")
    report = json.loads(raw)
    if not isinstance(report, dict) or report.get("commit") != expected_commit:
        raise EvidenceError("Pytest evidence commit mismatch")
    summary = report.get("summary")
    if (
        not isinstance(summary, dict)
        or type(summary.get("passed")) is not int
        or summary["passed"] <= 0
    ):
        raise EvidenceError("Invalid pytest summary")
    if any(
        type(summary.get(k, 0)) is not int or summary.get(k, 0) != 0
        for k in ("failed", "error")
    ):
        raise EvidenceError("Pytest failures present")
    return {
        "verified": True,
        "passed": summary["passed"],
        "production_authorized": False,
    }
