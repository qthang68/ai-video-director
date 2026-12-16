"""Concurrent replay verification worker for Windows spawn tests."""

from __future__ import annotations

import sqlite3

from orchestration.render_factory_artifact_integration import (
    BindingError,
    FactoryArtifactBinding,
)
from orchestration.render_trusted_claims_factory import TrustedClaimsFactory


def verify_worker(payload):
    factory = TrustedClaimsFactory(payload["jwks"], **payload["factory_args"])
    binding = FactoryArtifactBinding(payload["database"], factory)
    try:
        result = binding.verify(token=payload["token"], **payload["verify_args"])
        return {"status": "accepted", "authorized": result["production_authorized"]}
    except BindingError as exc:
        if str(exc) == "Artifact replay":
            return {"status": "replay", "authorized": False}
        return {"status": "binding_error", "detail": str(exc)}
    except sqlite3.OperationalError as exc:
        return {"status": "sqlite_error", "detail": str(exc)}
