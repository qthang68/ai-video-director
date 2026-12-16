import base64
import hashlib
import json
import time

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from orchestration.render_factory_artifact_integration import (
    BindingError,
    FactoryArtifactBinding,
)
from orchestration.render_trusted_claims_factory import TrustedClaimsFactory


def enc(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


@pytest.fixture
def env(tmp_path):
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
    factory = TrustedClaimsFactory(
        jwks,
        issuer="https://issuer.example",
        audience="release",
        repository="org/repo",
        workflow="release",
        commit="a" * 40,
    )
    artifact = tmp_path / "pytest.json"
    artifact.write_text('{"passed":673}')
    args = dict(
        run_id="123",
        run_attempt="1",
        repository="org/repo",
        workflow="release",
        commit="a" * 40,
        artifact_path=artifact,
        artifact_sha256=hashlib.sha256(artifact.read_bytes()).hexdigest(),
        now=now,
    )

    def sign(changes=None):
        claims = dict(
            iss="https://issuer.example",
            aud="release",
            repository="org/repo",
            workflow="release",
            sha="a" * 40,
            run_id="123",
            run_attempt="1",
            iat=now - 10,
            nbf=now - 10,
            exp=now + 300,
        )
        claims.update(changes or {})
        h = enc(json.dumps({"alg": "RS256", "kid": "k"}).encode())
        p = enc(json.dumps(claims).encode())
        return (
            h
            + "."
            + p
            + "."
            + enc(key.sign((h + "." + p).encode(), padding.PKCS1v15(), hashes.SHA256()))
        )

    return (
        FactoryArtifactBinding(tmp_path / "binding.sqlite3", factory),
        args,
        sign,
        tmp_path,
        factory,
    )


def test_signed_artifact(env):
    b, a, s, _, _ = env
    assert b.verify(token=s(), **a)["artifact_verified"]


def test_no_production_authorization(env):
    b, a, s, _, _ = env
    assert b.verify(token=s(), **a)["production_authorized"] is False


def test_dictionary_rejected(env):
    b, a, s, _, _ = env
    with pytest.raises((ValueError, TypeError, AttributeError)):
        b.verify(token={"run_id": "123"}, **a)


def test_run_id_mismatch(env):
    b, a, s, _, _ = env
    a["run_id"] = "other"
    with pytest.raises(BindingError):
        b.verify(token=s(), **a)


def test_attempt_mismatch(env):
    b, a, s, _, _ = env
    a["run_attempt"] = "2"
    with pytest.raises(BindingError):
        b.verify(token=s(), **a)


def test_commit_mismatch(env):
    b, a, s, _, _ = env
    a["commit"] = "b" * 40
    with pytest.raises(BindingError):
        b.verify(token=s(), **a)


def test_artifact_tamper(env):
    b, a, s, _, _ = env
    a["artifact_path"].write_text("changed")
    with pytest.raises(BindingError):
        b.verify(token=s(), **a)


def test_replay_after_restart(env):
    b, a, s, root, factory = env
    token = s()
    b.verify(token=token, **a)
    with pytest.raises(BindingError):
        FactoryArtifactBinding(root / "binding.sqlite3", factory).verify(
            token=token, **a
        )
