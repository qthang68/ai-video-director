"""Offline RS256 OIDC JWT signature and claim verification with pinned JWKS.
JWKS must be obtained and authenticated separately. Never grants paid access.
"""

import base64
import json
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa


class OIDCError(ValueError):
    pass


def _decode(value):
    try:
        return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except Exception as exc:
        raise OIDCError("Invalid base64url") from exc


def verify_oidc(
    token, jwks, *, issuer, audience, repository, workflow, commit, now=None
):
    try:
        parts = token.split(".")
        if len(parts) != 3:
            raise OIDCError("Invalid JWT format")
        header = json.loads(_decode(parts[0]))
        claims = json.loads(_decode(parts[1]))
        if not isinstance(header, dict) or not isinstance(claims, dict):
            raise OIDCError("Invalid JWT JSON")
        if header.get("alg") != "RS256" or header.get("typ") not in (None, "JWT"):
            raise OIDCError("Disallowed JWT algorithm")
        kid = header.get("kid")
        keys = [
            k
            for k in jwks["keys"]
            if k.get("kid") == kid
            and k.get("kty") == "RSA"
            and k.get("use", "sig") == "sig"
            and k.get("alg", "RS256") == "RS256"
        ]
        if not isinstance(kid, str) or len(keys) != 1:
            raise OIDCError("Untrusted signing key")
        key = keys[0]
        n = int.from_bytes(_decode(key["n"]), "big")
        e = int.from_bytes(_decode(key["e"]), "big")
        if n.bit_length() < 2048 or e != 65537:
            raise OIDCError("Weak RSA key")
        public = rsa.RSAPublicNumbers(e, n).public_key()
        public.verify(
            _decode(parts[2]),
            (parts[0] + "." + parts[1]).encode("ascii"),
            padding.PKCS1v15(),
            hashes.SHA256(),
        )
        current = int(time.time() if now is None else now)
        if claims.get("iss") != issuer or claims.get("aud") != audience:
            raise OIDCError("Issuer or audience mismatch")
        if (
            claims.get("repository") != repository
            or claims.get("workflow") != workflow
            or claims.get("sha") != commit
        ):
            raise OIDCError("Workflow identity mismatch")
        if any(type(claims.get(k)) is not int for k in ("iat", "nbf", "exp")):
            raise OIDCError("Missing time claims")
        if not (
            claims["iat"] <= current
            and claims["nbf"] <= current < claims["exp"]
            and claims["exp"] - claims["iat"] <= 3600
        ):
            raise OIDCError("Expired or invalid token")
        return {
            "signature_verified": True,
            "identity_verified": True,
            "production_authorized": False,
        }
    except (InvalidSignature, KeyError, TypeError, OverflowError, ValueError) as exc:
        raise OIDCError("OIDC verification failed") from exc
