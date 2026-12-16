"""Windows spawn concurrent replay tests, offline and fail closed."""

import base64
import concurrent.futures
import hashlib
import json
import multiprocessing
import sqlite3
import time

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from orchestration.render_concurrent_replay import verify_worker


def enc(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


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
    factory_args = dict(
        issuer="https://issuer.example",
        audience="release",
        repository="org/repo",
        workflow="release",
        commit="a" * 40,
    )
    claims = dict(
        iss=factory_args["issuer"],
        aud=factory_args["audience"],
        repository=factory_args["repository"],
        workflow=factory_args["workflow"],
        sha=factory_args["commit"],
        run_id="123",
        run_attempt="1",
        iat=now - 10,
        nbf=now - 10,
        exp=now + 300,
    )
    header = enc(json.dumps({"alg": "RS256", "kid": "k"}).encode())
    body = enc(json.dumps(claims).encode())
    message = (header + "." + body).encode()
    token = (
        header
        + "."
        + body
        + "."
        + enc(key.sign(message, padding.PKCS1v15(), hashes.SHA256()))
    )
    artifact = tmp_path / "artifact.json"
    artifact.write_text('{"passed":681}', encoding="utf-8")
    database = tmp_path / "replay.sqlite3"
    verify_args = dict(
        run_id="123",
        run_attempt="1",
        repository="org/repo",
        workflow="release",
        commit="a" * 40,
        artifact_path=str(artifact),
        artifact_sha256=hashlib.sha256(artifact.read_bytes()).hexdigest(),
        now=now,
    )
    return dict(
        database=str(database),
        jwks=jwks,
        factory_args=factory_args,
        token=token,
        verify_args=verify_args,
    )


def run_concurrent_verification(env):
    context = multiprocessing.get_context("spawn")

    with concurrent.futures.ProcessPoolExecutor(
        max_workers=4,
        mp_context=context,
    ) as pool:
        return list(
            pool.map(
                verify_worker,
                [env] * 4,
            )
        )


@pytest.fixture
def outcomes(env):
    return run_concurrent_verification(env), env


def test_four_workers(outcomes):
    results, _ = outcomes
    assert len(results) == 4


def test_exactly_one_accepted(outcomes):
    results, _ = outcomes
    assert sum(r["status"] == "accepted" for r in results) == 1, results


def test_three_replays(outcomes):
    results, _ = outcomes
    assert sum(r["status"] == "replay" for r in results) == 3, results


def test_no_sqlite_lock_errors(outcomes):
    results, _ = outcomes
    assert not any(r["status"] == "sqlite_error" for r in results), results


def test_identity_unique(outcomes):
    _, env = outcomes
    with sqlite3.connect(env["database"]) as db:
        assert db.execute("SELECT COUNT(*) FROM used_artifacts").fetchone()[0] == 1


def test_sqlite_integrity(outcomes):
    _, env = outcomes
    with sqlite3.connect(env["database"]) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_restart_replay(outcomes):
    _, env = outcomes
    assert verify_worker(env)["status"] == "replay"


def test_fail_closed(outcomes):
    results, _ = outcomes
    assert all(r.get("authorized") is False for r in results), results
