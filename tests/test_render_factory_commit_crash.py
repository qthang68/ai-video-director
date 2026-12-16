"""Eight crash-boundary tests using real FactoryArtifactBinding used_artifacts table."""

import base64
import hashlib
import json
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from orchestration.render_factory_artifact_integration import (
    BindingError,
    FactoryArtifactBinding,
)
from orchestration.render_trusted_claims_factory import TrustedClaimsFactory

CHILD = """import json,sys
from orchestration.render_trusted_claims_factory import TrustedClaimsFactory
from orchestration.render_factory_commit_crash import CrashInjectedFactoryBinding
p=json.load(open(sys.argv[1],encoding="utf-8"))
f=TrustedClaimsFactory(p["jwks"],**p["factory"])
CrashInjectedFactoryBinding(p["database"],f,crash_stage=sys.argv[2]).verify(token=p["token"],**p["args"])
"""


def enc(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


@pytest.fixture
def env(tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub = key.public_key().public_numbers()
    jwks = {
        "keys": [
            {
                "kid": "k",
                "kty": "RSA",
                "n": enc(pub.n.to_bytes(256, "big")),
                "e": enc(pub.e.to_bytes(3, "big")),
            }
        ]
    }
    now = int(time.time())
    factory = dict(
        issuer="https://issuer.example",
        audience="release",
        repository="org/repo",
        workflow="release",
        commit="a" * 40,
    )
    claims = dict(
        iss=factory["issuer"],
        aud=factory["audience"],
        repository=factory["repository"],
        workflow=factory["workflow"],
        sha=factory["commit"],
        run_id="123",
        run_attempt="1",
        iat=now - 10,
        nbf=now - 10,
        exp=now + 300,
    )
    h = enc(json.dumps({"alg": "RS256", "kid": "k"}).encode())
    b = enc(json.dumps(claims).encode())
    token = (
        h
        + "."
        + b
        + "."
        + enc(key.sign((h + "." + b).encode(), padding.PKCS1v15(), hashes.SHA256()))
    )
    artifact = tmp_path / "artifact.json"
    artifact.write_text("{}")
    database = tmp_path / "ledger.sqlite3"
    args = dict(
        run_id="123",
        run_attempt="1",
        repository="org/repo",
        workflow="release",
        commit="a" * 40,
        artifact_path=str(artifact),
        artifact_sha256=hashlib.sha256(artifact.read_bytes()).hexdigest(),
        now=now,
    )
    payload = dict(
        jwks=jwks, factory=factory, token=token, database=str(database), args=args
    )
    config = tmp_path / "config.json"
    config.write_text(json.dumps(payload))
    return payload, config


def inject(env, stage):
    p, config = env
    result = subprocess.run(
        [sys.executable, "-c", CHILD, str(config), stage],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 93, result.stderr


def count(env):
    with sqlite3.connect(env[0]["database"]) as db:
        return db.execute("SELECT COUNT(*) FROM used_artifacts").fetchone()[0]


def retry(env):
    p = env[0]
    f = TrustedClaimsFactory(p["jwks"], **p["factory"])
    return FactoryArtifactBinding(p["database"], f).verify(
        token=p["token"], **p["args"]
    )


def test_before_commit_rolls_back(env):
    inject(env, "BEFORE_COMMIT")
    assert count(env) == 0


def test_after_commit_persists(env):
    inject(env, "AFTER_COMMIT")
    assert count(env) == 1


def test_before_commit_retry_accepted(env):
    inject(env, "BEFORE_COMMIT")
    assert retry(env)["artifact_verified"]


def test_after_commit_retry_rejected(env):
    inject(env, "AFTER_COMMIT")
    with pytest.raises(BindingError, match="replay"):
        retry(env)


def test_exactly_once(env):
    inject(env, "BEFORE_COMMIT")
    retry(env)
    with pytest.raises(BindingError):
        retry(env)
    assert count(env) == 1


def test_integrity(env):
    inject(env, "BEFORE_COMMIT")
    with sqlite3.connect(env[0]["database"]) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_restart_replay(env):
    inject(env, "AFTER_COMMIT")
    with pytest.raises(BindingError):
        retry(env)


def test_fail_closed(env):
    inject(env, "BEFORE_COMMIT")
    assert retry(env)["production_authorized"] is False
