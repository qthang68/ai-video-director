import base64
import json
import time

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from orchestration.render_trusted_claims import (
    ClaimsError,
    VerifiedClaims,
    authenticate_claims,
    require_verified_claims,
)


def b64(x):
    return base64.urlsafe_b64encode(x).rstrip(b"=").decode()


@pytest.fixture
def env():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    n = key.public_key().public_numbers()
    jwks = {
        "keys": [
            {
                "kid": "k",
                "kty": "RSA",
                "n": b64(n.n.to_bytes(256, "big")),
                "e": b64(n.e.to_bytes(3, "big")),
            }
        ]
    }
    now = int(time.time())
    kwargs = dict(
        issuer="https://issuer.example",
        audience="release",
        repository="org/repo",
        workflow="release",
        commit="a" * 40,
        now=now,
    )

    def sign(changes=None):
        p = dict(
            iss=kwargs["issuer"],
            aud=kwargs["audience"],
            repository=kwargs["repository"],
            workflow=kwargs["workflow"],
            sha=kwargs["commit"],
            run_id="123",
            iat=now - 5,
            nbf=now - 5,
            exp=now + 300,
        )
        p.update(changes or {})
        h = b64(json.dumps({"alg": "RS256", "kid": "k"}).encode())
        body = b64(json.dumps(p).encode())
        msg = (h + "." + body).encode()
        return (
            h
            + "."
            + body
            + "."
            + b64(key.sign(msg, padding.PKCS1v15(), hashes.SHA256()))
        )

    return sign, jwks, kwargs


def test_authenticated_claims(env):
    s, j, k = env
    assert authenticate_claims(s(), j, **k).run_id == "123"


def test_reject_dictionary():
    with pytest.raises(ClaimsError):
        require_verified_claims({"run_id": "123"})


def test_reject_manual_construction():
    with pytest.raises(ClaimsError):
        VerifiedClaims(None, "r", "w", "c", "id")


def test_missing_signed_run_id(env):
    s, j, k = env
    with pytest.raises(ClaimsError):
        authenticate_claims(s({"run_id": ""}), j, **k)


def test_wrong_repository(env):

    sign, jwks, kwargs = env

    # Sign JWT with original repository.
    token = sign()

    # Change expected repository AFTER signing.
    kwargs["repository"] = "other"

    with pytest.raises(ValueError):
        authenticate_claims(
            token,
            jwks,
            **kwargs,
        )


def test_wrong_commit(env):

    sign, jwks, kwargs = env

    # Sign JWT with original commit.
    token = sign()

    # Change expected commit AFTER signing.
    kwargs["commit"] = "b" * 40

    with pytest.raises(ValueError):
        authenticate_claims(
            token,
            jwks,
            **kwargs,
        )


def test_tampered_token(env):
    s, j, k = env
    t = s().split(".")
    t[1] = b64(b"{}")
    with pytest.raises(ValueError):
        authenticate_claims(".".join(t), j, **k)


def test_verified_type_required(env):
    s, j, k = env
    value = authenticate_claims(s(), j, **k)
    assert require_verified_claims(value) is value
