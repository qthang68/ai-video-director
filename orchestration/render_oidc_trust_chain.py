"""Offline end-to-end OIDC trust chain. Paid authorization is always denied."""

import base64
import json

from orchestration.render_ci_provenance_replay import CIProvenanceReplay
from orchestration.render_oidc_signature import OIDCError, verify_oidc
from orchestration.render_trusted_jwks import TrustedJWKS


class OIDCTrustChain:
    def __init__(self, discovery, replay_database, *, jwks_transport):
        self.discovery = discovery
        self.replay = CIProvenanceReplay(replay_database)
        self.jwks_transport = jwks_transport
        self._jwks = None

    def verify(
        self,
        token,
        *,
        audience,
        repository,
        workflow,
        commit,
        provider,
        run_id,
        artifact_path,
        artifact_sha256,
        observed_at,
        now=None,
    ):
        metadata = self.discovery.discover()
        if (
            not metadata.get("verified")
            or metadata.get("issuer") != self.discovery.issuer
        ):
            raise OIDCError("Untrusted discovery")
        if self._jwks is None:
            self._jwks = TrustedJWKS(
                self.discovery.issuer,
                metadata["jwks_uri"],
                transport=self.jwks_transport,
            )
        try:
            header = json.loads(base64.urlsafe_b64decode(token.split(".")[0] + "==="))
            kid = header["kid"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise OIDCError("Malformed JWT header") from exc
        keys = self._jwks.for_kid(kid)
        signature = verify_oidc(
            token,
            keys,
            issuer=self.discovery.issuer,
            audience=audience,
            repository=repository,
            workflow=workflow,
            commit=commit,
            now=now,
        )
        replay = self.replay.verify(
            provider=provider,
            run_id=run_id,
            commit_sha=commit,
            artifact_path=artifact_path,
            artifact_sha256=artifact_sha256,
            observed_at=observed_at,
        )
        return {
            "signature_verified": signature["signature_verified"],
            "replay_recorded": True,
            "verified": False,
            "decision": "NO-GO",
            "production_authorized": False,
            "reason": replay["reason"],
        }
