"""Opaque verified-claims boundary. Offline proof, not paid authorization."""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass

from orchestration.render_oidc_signature import verify_oidc


class ClaimsError(ValueError):
    pass


_SECRET = object()


@dataclass(frozen=True, init=False)
class VerifiedClaims:
    repository: str
    workflow: str
    commit: str
    run_id: str

    def __init__(self, secret, repository, workflow, commit, run_id):
        if secret is not _SECRET:
            raise ClaimsError("VerifiedClaims cannot be self-declared")
        for name, value in [
            ("repository", repository),
            ("workflow", workflow),
            ("commit", commit),
            ("run_id", run_id),
        ]:
            object.__setattr__(self, name, value)


def authenticate_claims(
    token, jwks, *, issuer, audience, repository, workflow, commit, now=None
):
    verify_oidc(
        token,
        jwks,
        issuer=issuer,
        audience=audience,
        repository=repository,
        workflow=workflow,
        commit=commit,
        now=now,
    )
    try:
        payload = token.split(".")[1]
        claims = json.loads(
            base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
        )
        run_id = claims["run_id"]
        if not isinstance(run_id, str) or not run_id.strip():
            raise ValueError()
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise ClaimsError("Missing signed run_id") from exc
    return VerifiedClaims(_SECRET, repository, workflow, commit, run_id)


def require_verified_claims(value):
    if type(value) is not VerifiedClaims:
        raise ClaimsError("Authenticated claims required")
    return value
