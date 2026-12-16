"""
V3 Concurrent Checkpoint Writers Tests.

Windows-compatible multiprocessing.

Tests concurrent checkpoint updates
against SQLite audit hash chain.

No paid provider API calls.
"""

from __future__ import annotations

import concurrent.futures
import multiprocessing as mp
import sqlite3

import pytest

from orchestration.render_billing_immutable_ledger import (
    ImmutableBillingLedger,
)
from orchestration.render_checkpoint_monotonic import (
    MonotonicCheckpoint,
)
from orchestration.render_checkpoint_reconciliation import (
    CheckpointReconciliation,
)
from orchestration.render_job_repository import (
    RenderJobRepository,
)

# ---------------------------------------------------------
# Worker functions
# ---------------------------------------------------------


def worker_update(args):

    database, checkpoint_path = args

    repo = RenderJobRepository(database)

    checkpoint = MonotonicCheckpoint(
        repo,
        checkpoint_path,
    )

    return checkpoint.update()


def worker_verify(args):

    database, checkpoint_path = args

    repo = RenderJobRepository(database)

    checkpoint = MonotonicCheckpoint(
        repo,
        checkpoint_path,
    )

    return checkpoint.verify()


def run_parallel(worker, args):

    context = mp.get_context("spawn")

    with concurrent.futures.ProcessPoolExecutor(
        max_workers=4,
        mp_context=context,
    ) as pool:
        return list(pool.map(worker, args))


# ---------------------------------------------------------
# Fixture
# ---------------------------------------------------------


@pytest.fixture
def env(tmp_path):

    database = tmp_path / "jobs.sqlite3"

    repo = RenderJobRepository(database)

    ledger = ImmutableBillingLedger(repo)

    ledger.append(
        "event-001",
        "TEST",
        {"value": 1},
    )

    checkpoint_path = tmp_path / "checkpoint.json"

    checkpoint = MonotonicCheckpoint(
        repo,
        checkpoint_path,
    )

    checkpoint.update()

    return (
        database,
        checkpoint_path,
        repo,
        ledger,
    )


def checkpoint(env):

    return MonotonicCheckpoint(
        RenderJobRepository(env[0]),
        env[1],
    )


# ---------------------------------------------------------
# Test 1: Four concurrent writers
# ---------------------------------------------------------


def test_four_concurrent_writers(env):

    args = [(str(env[0]), str(env[1]))] * 4

    results = run_parallel(
        worker_update,
        args,
    )

    assert len(results) == 4

    assert all(result["sequence"] == 1 for result in results)

    assert checkpoint(env).verify()["verified"]


# ---------------------------------------------------------
# Test 2: Concurrent update after new event
# ---------------------------------------------------------


def test_concurrent_update_after_append(env):

    env[3].append(
        "event-002",
        "TEST",
        {"value": 2},
    )

    args = [(str(env[0]), str(env[1]))] * 4

    results = run_parallel(
        worker_update,
        args,
    )

    assert all(result["sequence"] == 2 for result in results)

    assert checkpoint(env)._load()["sequence"] == 2


# ---------------------------------------------------------
# Test 3: No checkpoint sequence regression
# ---------------------------------------------------------


def test_sequence_never_regresses(env):

    env[3].append(
        "event-002",
        "TEST",
        {"value": 2},
    )

    checkpoint(env).update()

    args = [(str(env[0]), str(env[1]))] * 4

    run_parallel(
        worker_update,
        args,
    )

    assert checkpoint(env)._load()["sequence"] == 2


# ---------------------------------------------------------
# Test 4: Hash chain remains valid
# ---------------------------------------------------------


def test_hash_chain_valid_after_concurrency(env):

    args = [(str(env[0]), str(env[1]))] * 4

    run_parallel(
        worker_update,
        args,
    )

    assert env[3].verify_chain()


# ---------------------------------------------------------
# Test 5: Concurrent verification
# ---------------------------------------------------------


def test_four_concurrent_verifiers(env):

    args = [(str(env[0]), str(env[1]))] * 4

    results = run_parallel(
        worker_verify,
        args,
    )

    assert len(results) == 4

    assert all(result["verified"] for result in results)


# ---------------------------------------------------------
# Test 6: Reconciliation remains consistent
# ---------------------------------------------------------


def test_reconciliation_after_concurrency(env):

    args = [(str(env[0]), str(env[1]))] * 4

    run_parallel(
        worker_update,
        args,
    )

    report = CheckpointReconciliation(
        env[2],
        env[1],
    ).inspect()

    assert report["status"] == "CONSISTENT"

    assert report["safe_to_settle"] is False


# ---------------------------------------------------------
# Test 7: SQLite integrity
# ---------------------------------------------------------


def test_sqlite_integrity_after_concurrency(env):

    args = [(str(env[0]), str(env[1]))] * 4

    run_parallel(
        worker_update,
        args,
    )

    with sqlite3.connect(env[0]) as db:
        result = db.execute("PRAGMA integrity_check").fetchone()[0]

    assert result == "ok"


# ---------------------------------------------------------
# Test 8: Restart persistence
# ---------------------------------------------------------


def test_restart_preserves_checkpoint(env):

    env[3].append(
        "event-002",
        "TEST",
        {"value": 2},
    )

    args = [(str(env[0]), str(env[1]))] * 4

    run_parallel(
        worker_update,
        args,
    )

    reopened = RenderJobRepository(env[0])

    restored = MonotonicCheckpoint(
        reopened,
        env[1],
    )

    assert restored._load()["sequence"] == 2

    assert restored.verify()["verified"]

    assert restored.verify()["safe_to_settle"] is False
