"""Offline CI evidence validation. Fail closed: metadata is not CI authentication."""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path


class CIAttestationError(ValueError):
    pass


class CIAttestationVerifier:
    def __init__(self, max_age_seconds=86400):
        if type(max_age_seconds) is not int or not 1 <= max_age_seconds <= 86400:
            raise CIAttestationError("Invalid freshness limit")
        self.max_age_seconds = max_age_seconds

    def verify(
        self, *, report_path, sha256, commit, run_id, provider, observed_at, now=None
    ):
        reasons = []
        current = now or datetime.now(UTC)
        try:
            observed = datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
            if observed.tzinfo is None or current.tzinfo is None:
                raise ValueError()
            age = (current - observed).total_seconds()
            if age < 0 or age > self.max_age_seconds:
                reasons.append("stale or future evidence")
        except (ValueError, TypeError, AttributeError):
            reasons.append("invalid timestamp")
        if provider not in ("github-actions", "azure-pipelines"):
            reasons.append("unknown CI provider")
        if not isinstance(run_id, str) or not run_id.strip():
            reasons.append("missing CI run identity")
        if (
            not isinstance(commit, str)
            or len(commit) not in (40, 64)
            or any(c not in "0123456789abcdefABCDEF" for c in commit)
        ):
            reasons.append("invalid commit")
        try:
            data = Path(report_path).read_bytes()
            if hashlib.sha256(data).hexdigest() != sha256:
                reasons.append("artifact hash mismatch")
            report = json.loads(data)
            if report.get("commit") != commit:
                reasons.append("commit mismatch")
        except (OSError, ValueError, TypeError, AttributeError):
            reasons.append("invalid report")
        reasons.append("CI provenance not independently authenticated")
        return {
            "verified": False,
            "production_authorized": False,
            "decision": "NO-GO",
            "reasons": reasons,
        }
