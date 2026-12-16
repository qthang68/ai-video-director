import base64
import json
import time

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from orchestration.render_trusted_claims_factory import (
    FactoryError,
    TrustedClaimsFactory,
)


def enc(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


@pytest.fixture
def env():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    numbers = key.public_key().public_numbers()
    jwks = {
        "keys": [
            {
                "kid": "k",
                "kty": "RSA",
                "n": enc(numbers.n.to_bytes(256, "big")),
                "e": enc(numbers.e.to_bytes(3, "big")),
            }
        ]
    }
    now = int(time.time())
    expected = dict(
        issuer="https://issuer.example",
        audience="release",
        repository="org/repo",
        workflow="release",
        commit="a" * 40,
    )
    factory = TrustedClaimsFactory(jwks, **expected)

    def sign(changes=None):
        claims = dict(
            iss=expected["issuer"],
            aud=expected["audience"],
            repository=expected["repository"],
            workflow=expected["workflow"],
            sha=expected["commit"],
            run_id="123",
            run_attempt="1",
            iat=now - 10,
            nbf=now - 10,
            exp=now + 300,
        )
        claims.update(changes or {})
        h = enc(json.dumps({"alg": "RS256", "kid": "k"}).encode())
        p = enc(json.dumps(claims).encode())
        signature = key.sign(
            (h + "." + p).encode(), padding.PKCS1v15(), hashes.SHA256()
        )
        return h + "." + p + "." + enc(signature)

    return factory, sign, now


def test_signed_claims(env):
    f, s, n = env
    assert f.authenticate(s(), now=n).run_id == "123"


def test_run_attempt(env):
    f, s, n = env
    assert f.authenticate(s(), now=n).run_attempt == "1"


def test_missing_run_id(env):
    f, s, n = env
    with pytest.raises(FactoryError):
        f.authenticate(s({"run_id": ""}), now=n)


def test_missing_attempt(env):
    f, s, n = env
    with pytest.raises(FactoryError):
        f.authenticate(s({"run_attempt": ""}), now=n)


def test_wrong_repository(env):
    f, s, n = env
    with pytest.raises(ValueError):
        f.authenticate(s({"repository": "other"}), now=n)


def test_wrong_commit(env):
    f, s, n = env
    with pytest.raises(ValueError):
        f.authenticate(s({"sha": "b" * 40}), now=n)


def test_tampered_token(env):
    f, s, n = env
    parts = s().split(".")
    parts[1] = enc(b"{}")
    with pytest.raises(ValueError):
        f.authenticate(".".join(parts), now=n)


def test_no_authorization_field(env):
    f, s, n = env
    assert not hasattr(f.authenticate(s(), now=n), "production_authorized")
