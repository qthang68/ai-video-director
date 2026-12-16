import base64
import hashlib
import json
import time
from datetime import UTC, datetime

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from orchestration.render_ci_provenance_replay import ProvenanceError
from orchestration.render_oidc_signature import OIDCError
from orchestration.render_oidc_trust_chain import OIDCTrustChain


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


@pytest.fixture
def env(tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    n = key.public_key().public_numbers()
    jwks = {
        "keys": [
            {
                "kid": "k",
                "kty": "RSA",
                "alg": "RS256",
                "n": b64(n.n.to_bytes(256, "big")),
                "e": b64(n.e.to_bytes(3, "big")),
            }
        ]
    }

    class Discovery:
        issuer = "https://issuer.example"

        def discover(self):
            return {
                "verified": True,
                "issuer": self.issuer,
                "jwks_uri": self.issuer + "/keys",
            }

    chain = OIDCTrustChain(
        Discovery(), tmp_path / "replay.sqlite3", jwks_transport=lambda _: jwks
    )
    artifact = tmp_path / "report.json"
    artifact.write_text("{}")
    args = dict(
        audience="release",
        repository="org/repo",
        workflow="release",
        commit="a" * 40,
        provider="github-actions",
        run_id="1",
        artifact_path=artifact,
        artifact_sha256=hashlib.sha256(artifact.read_bytes()).hexdigest(),
        observed_at=datetime.now(UTC).isoformat(),
    )

    def sign(changes=None):
        now = int(time.time())
        claims = dict(
            iss="https://issuer.example",
            aud="release",
            repository="org/repo",
            workflow="release",
            sha="a" * 40,
            iat=now - 10,
            nbf=now - 10,
            exp=now + 300,
        )
        claims.update(changes or {})
        h = b64(json.dumps({"alg": "RS256", "kid": "k"}).encode())
        p = b64(json.dumps(claims).encode())
        msg = (h + "." + p).encode()
        return (
            h + "." + p + "." + b64(key.sign(msg, padding.PKCS1v15(), hashes.SHA256()))
        )

    return chain, args, sign, jwks


def test_valid_chain_still_no_go(env):
    c, a, s, j = env
    assert c.verify(s(), **a)["decision"] == "NO-GO"


def test_no_paid_authorization(env):
    c, a, s, j = env
    assert c.verify(s(), **a)["production_authorized"] is False


def test_replay(env):
    c, a, s, j = env
    t = s()
    c.verify(t, **a)
    with pytest.raises(ProvenanceError):
        c.verify(t, **a)


def test_wrong_issuer(env):
    c, a, s, j = env
    with pytest.raises(OIDCError):
        c.verify(s({"iss": "wrong"}), **a)


def test_wrong_audience(env):
    c, a, s, j = env
    with pytest.raises(OIDCError):
        c.verify(s({"aud": "wrong"}), **a)


def test_wrong_commit(env):
    c, a, s, j = env
    with pytest.raises(OIDCError):
        c.verify(s({"sha": "b" * 40}), **a)


def test_unknown_kid(env):
    c, a, s, j = env
    j["keys"][0]["kid"] = "other"
    with pytest.raises(ValueError):
        c.verify(s(), **a)


def test_artifact_tamper(env):
    c, a, s, j = env
    a["artifact_path"].write_text("tampered")
    with pytest.raises(ProvenanceError):
        c.verify(s(), **a)
