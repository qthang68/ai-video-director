"""
V3 Simultaneous Writer Crash Injection.

Tests SQLite lock recovery when one writer crashes
while three other processes compete for the lock.

Windows compatible.
No paid provider calls.
"""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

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
from orchestration.render_cost_guard import (
    RenderCostGuard,
)
from orchestration.render_job_repository import (
    RenderJobRepository,
)

HOLDER = """
import sqlite3
import sys
import time

from pathlib import Path

db = sqlite3.connect(
    sys.argv[1],
    timeout=20,
    isolation_level=None,
)

db.execute("BEGIN IMMEDIATE")

db.execute(
    "INSERT INTO lock_probe VALUES ('uncommitted')"
)

Path(sys.argv[2]).write_text("locked")

while True:
    time.sleep(1)
"""


WRITER = """
import sys

from pathlib import Path

from orchestration.render_job_repository import (
    RenderJobRepository,
)

from orchestration.render_checkpoint_monotonic import (
    MonotonicCheckpoint,
)

Path(sys.argv[3]).write_text("started")

repo = RenderJobRepository(sys.argv[1])

checkpoint = MonotonicCheckpoint(
    repo,
    sys.argv[2],
)

checkpoint.update()
"""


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

    ledger.append(
        "event-002",
        "TEST",
        {"value": 2},
    )

    with repo.connection() as db:
        db.execute(
            """
            CREATE TABLE lock_probe (
                value TEXT UNIQUE
            )
            """
        )

    guard = RenderCostGuard(repo)

    guard.set_limits(
        "p",
        project_budget="5.00",
        daily_budget="5.00",
        per_job_budget="2.00",
    )

    job = repo.create_job(
        project_id="p",
        scene_id="s",
        provider="mock",
        model="test",
        request={},
    )

    guard.reserve(
        job["job_id"],
        "1.00",
        confirmed=True,
    )

    return database, checkpoint_path, job["job_id"]


def child_env():

    root = Path(__file__).resolve().parents[1]

    environment = os.environ.copy()

    environment["PYTHONPATH"] = os.pathsep.join(
        filter(
            None,
            [
                str(root),
                environment.get("PYTHONPATH"),
            ],
        )
    )

    return root, environment


def wait_for(path, timeout=15):

    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        if path.exists():
            return

        time.sleep(0.05)

    raise AssertionError(f"Signal not received: {path}")


def run_contention(env, tmp_path):

    root, environment = child_env()

    ready = tmp_path / "holder.ready"

    holder = subprocess.Popen(
        [
            sys.executable,
            "-c",
            HOLDER,
            str(env[0]),
            str(ready),
        ],
        cwd=root,
        env=environment,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )

    writers = []

    try:
        wait_for(ready)

        for index in range(3):
            started = tmp_path / f"writer-{index}.ready"

            process = subprocess.Popen(
                [
                    sys.executable,
                    "-c",
                    WRITER,
                    str(env[0]),
                    str(env[1]),
                    str(started),
                ],
                cwd=root,
                env=environment,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )

            writers.append((process, started))

        for process, started in writers:
            wait_for(started)

        # Confirm the holder still owns the lock.
        assert holder.poll() is None

        # Terminate the lock holder.
        holder.kill()
        holder.communicate(timeout=5)

        results = []

        for process, _ in writers:
            stdout, stderr = process.communicate(timeout=30)

            results.append(
                {
                    "returncode": process.returncode,
                    "stderr": stderr.decode(errors="replace"),
                }
            )

        return results

    finally:
        if holder.poll() is None:
            holder.kill()
            holder.communicate(timeout=5)

        for process, _ in writers:
            if process.poll() is None:
                process.kill()

            process.communicate()


def inspect(env):

    repo = RenderJobRepository(env[0])

    return CheckpointReconciliation(
        repo,
        env[1],
    ).inspect()


def test_three_writers_continue_after_holder_crash(
    env,
    tmp_path,
):

    results = run_contention(env, tmp_path)

    assert len(results) == 3

    failed = [
        {
            "worker": index,
            "returncode": result["returncode"],
            "stdout": result.get("stdout", ""),
            "stderr": result.get("stderr", ""),
        }
        for index, result in enumerate(results)
        if result["returncode"] != 0
    ]

    assert not failed, f"Checkpoint worker failures: {failed!r}"


def test_uncommitted_holder_write_rolled_back(
    env,
    tmp_path,
):

    run_contention(env, tmp_path)

    with sqlite3.connect(env[0]) as db:
        count = db.execute("SELECT COUNT(*) FROM lock_probe").fetchone()[0]

    assert count == 0


def test_checkpoint_reaches_latest_sequence(
    env,
    tmp_path,
):
    results = run_contention(env, tmp_path)

    # Every worker must finish successfully.
    assert len(results) == 3

    assert all(result["returncode"] == 0 for result in results), results

    checkpoint = MonotonicCheckpoint(
        RenderJobRepository(env[0]),
        env[1],
    )

    # Checkpoint must reflect the latest audit event.
    assert checkpoint._load()["sequence"] == 2

    # Verify the checkpoint against SQLite.
    verification = checkpoint.verify()

    assert verification["verified"] is True
    assert verification["safe_to_settle"] is False


def test_reconciliation_consistent(
    env,
    tmp_path,
):

    run_contention(env, tmp_path)

    assert inspect(env)["status"] == "CONSISTENT"


def test_hash_chain_integrity(
    env,
    tmp_path,
):

    run_contention(env, tmp_path)

    repo = RenderJobRepository(env[0])

    assert ImmutableBillingLedger(repo).verify_chain()


def test_sqlite_integrity_after_crash(
    env,
    tmp_path,
):

    run_contention(env, tmp_path)

    with sqlite3.connect(env[0]) as db:
        result = db.execute("PRAGMA integrity_check").fetchone()[0]

    assert result == "ok"


def test_cost_reservation_preserved(
    env,
    tmp_path,
):

    repo = RenderJobRepository(env[0])

    with repo.connection() as db:
        before = dict(
            db.execute(
                """
                SELECT state, reserved, actual
                FROM cost_reservations
                WHERE job_id = ?
                """,
                (env[2],),
            ).fetchone()
        )

    run_contention(env, tmp_path)

    with repo.connection() as db:
        after = dict(
            db.execute(
                """
                SELECT state, reserved, actual
                FROM cost_reservations
                WHERE job_id = ?
                """,
                (env[2],),
            ).fetchone()
        )

    assert before == after

    assert after["state"] == "RESERVED"


def test_restart_recovery_fail_closed(
    env,
    tmp_path,
):

    run_contention(env, tmp_path)

    reopened = RenderJobRepository(env[0])

    report = CheckpointReconciliation(
        reopened,
        env[1],
    ).inspect()

    assert inspect(env)["status"] == "CONSISTENT"

    if report["status"] == "CHECKPOINT_BEHIND_CHAIN":
        # Recovery requires independent reconciliation.
        assert report.get("production_authorized") is not True
        assert report.get("safe_to_settle") is not True

    elif report["status"] == "CONSISTENT":
        # Consistency alone must not authorize paid operations.
        assert report.get("production_authorized") is not True

    assert report["safe_to_settle"] is False
