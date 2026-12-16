import base64
import json
import time

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from orchestration.render_oidc_signature import OIDCError, verify_oidc


def b64(x):
    return base64.urlsafe_b64encode(x).rstrip(b"=").decode()


@pytest.fixture
def fixture():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    numbers = private.public_key().public_numbers()
    jwks = {
        "keys": [
            {
                "kid": "k1",
                "kty": "RSA",
                "alg": "RS256",
                "n": b64(numbers.n.to_bytes(256, "big")),
                "e": b64(numbers.e.to_bytes(3, "big")),
            }
        ]
    }
    now = int(time.time())
    claims = {
        "iss": "https://issuer.example",
        "aud": "video-release",
        "repository": "org/repo",
        "workflow": "release",
        "sha": "a" * 40,
        "iat": now - 10,
        "nbf": now - 10,
        "exp": now + 300,
    }

    def sign(changes=None):
        payload = dict(claims)
        payload.update(changes or {})
        h = b64(json.dumps({"alg": "RS256", "kid": "k1", "typ": "JWT"}).encode())
        p = b64(json.dumps(payload).encode())
        msg = (h + "." + p).encode()
        sig = private.sign(msg, padding.PKCS1v15(), hashes.SHA256())
        return h + "." + p + "." + b64(sig)

    kwargs = dict(
        issuer=claims["iss"],
        audience=claims["aud"],
        repository=claims["repository"],
        workflow=claims["workflow"],
        commit=claims["sha"],
        now=now,
    )
    return sign, jwks, kwargs


def test_valid_signature(fixture):
    s, j, k = fixture
    assert verify_oidc(s(), j, **k)["signature_verified"]


def test_no_paid_authorization(fixture):
    s, j, k = fixture
    assert verify_oidc(s(), j, **k)["production_authorized"] is False


def test_wrong_issuer(fixture):
    s, j, k = fixture
    k["issuer"] = "wrong"
    pytest.raises(OIDCError, verify_oidc, s(), j, **k)


def test_wrong_audience(fixture):
    s, j, k = fixture
    k["audience"] = "wrong"
    pytest.raises(OIDCError, verify_oidc, s(), j, **k)


def test_expired(fixture):
    s, j, k = fixture
    pytest.raises(OIDCError, verify_oidc, s({"exp": k["now"] - 1}), j, **k)


def test_wrong_commit(fixture):
    s, j, k = fixture
    k["commit"] = "b" * 40
    pytest.raises(OIDCError, verify_oidc, s(), j, **k)


def test_tampered_signature(fixture):
    s, j, k = fixture
    t = s()
    parts = t.split(".")
    parts[1] = b64(b"{}")
    pytest.raises(OIDCError, verify_oidc, ".".join(parts), j, **k)


def test_unknown_kid(fixture):
    s, j, k = fixture
    j["keys"][0]["kid"] = "other"
    pytest.raises(OIDCError, verify_oidc, s(), j, **k)
