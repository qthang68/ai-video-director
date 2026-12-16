"""Factory for signed OIDC claims. Type boundary only; never authorizes production."""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass

from orchestration.render_oidc_signature import verify_oidc


class FactoryError(ValueError):
    pass


@dataclass(frozen=True)
class ClaimsIdentity:
    issuer: str
    audience: str
    repository: str
    workflow: str
    commit: str
    run_id: str
    run_attempt: str


class TrustedClaimsFactory:
    def __init__(self, jwks, *, issuer, audience, repository, workflow, commit):
        self._jwks = jwks
        self._expected = dict(
            issuer=issuer,
            audience=audience,
            repository=repository,
            workflow=workflow,
            commit=commit,
        )

    def authenticate(self, token, *, now=None):
        verify_oidc(token, self._jwks, **self._expected, now=now)
        try:
            encoded = token.split(".")[1]
            payload = json.loads(
                base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
            )
            run_id = payload["run_id"]
            attempt = payload["run_attempt"]
            if not isinstance(run_id, str) or not run_id.strip():
                raise ValueError("Invalid run_id")
            if (
                not isinstance(attempt, str)
                or not attempt.isdecimal()
                or int(attempt) < 1
            ):
                raise ValueError("Invalid run_attempt")
        except (IndexError, KeyError, TypeError, ValueError) as exc:
            raise FactoryError("Missing or invalid signed run identity") from exc
        return ClaimsIdentity(**self._expected, run_id=run_id, run_attempt=attempt)
