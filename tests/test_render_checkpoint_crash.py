"""
V3 Checkpoint Crash Safety Tests.

Tests real subprocess termination at checkpoint
file replacement boundaries.

Compatible with Windows and Python 3.14.

Security:
- Temporary SQLite database only.
- No paid provider API calls.
- No automatic settlement.
- No reservation release.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from orchestration.render_billing_immutable_ledger import (
    ImmutableBillingLedger,
)
from orchestration.render_checkpoint_monotonic import (
    MonotonicCheckpoint,
)
from orchestration.render_job_repository import (
    RenderJobRepository,
)

# ---------------------------------------------------------
# Child process code
# ---------------------------------------------------------

CHILD = """
import os
import sys

from orchestration.render_job_repository import (
    RenderJobRepository,
)

from orchestration.render_checkpoint_monotonic import (
    MonotonicCheckpoint,
)


class CrashCheckpoint(MonotonicCheckpoint):

    def _crash_hook(self, point):

        target = sys.argv[3]

        if point == target:
            os._exit(93)


repo = RenderJobRepository(
    sys.argv[1]
)

checkpoint = CrashCheckpoint(
    repo,
    sys.argv[2],
)

checkpoint.update()
"""


# ---------------------------------------------------------
# Test fixture
# ---------------------------------------------------------


@pytest.fixture
def env(tmp_path):

    database = tmp_path / "jobs.sqlite3"

    repo = RenderJobRepository(database)

    ledger = ImmutableBillingLedger(repo)

    # First audit event.
    ledger.append(
        "event-001",
        "TEST",
        {
            "value": 1,
        },
    )

    checkpoint_path = tmp_path / "checkpoint.json"

    checkpoint = MonotonicCheckpoint(
        repo,
        checkpoint_path,
    )

    # Initial checkpoint at sequence 1.
    checkpoint.update()

    # Add another audit event.
    # Database head is now sequence 2.
    ledger.append(
        "event-002",
        "TEST",
        {
            "value": 2,
        },
    )

    return (
        database,
        checkpoint_path,
    )


# ---------------------------------------------------------
# Subprocess crash helper
# ---------------------------------------------------------


def crash(env, point):

    database, checkpoint_path = env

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

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            CHILD,
            str(database),
            str(checkpoint_path),
            point,
        ],
        cwd=root,
        env=environment,
        capture_output=True,
        text=True,
        timeout=20,
    )

    assert result.returncode == 93, (
        f"Expected crash exit code 93, "
        f"got {result.returncode}\n"
        f"STDOUT:\n{result.stdout}\n"
        f"STDERR:\n{result.stderr}"
    )


# ---------------------------------------------------------
# Test 1: Crash before os.replace()
# ---------------------------------------------------------


def test_crash_before_replace(env):

    crash(
        env,
        "BEFORE_REPLACE",
    )

    repo = RenderJobRepository(env[0])

    checkpoint = MonotonicCheckpoint(
        repo,
        env[1],
    )

    # Old checkpoint must remain unchanged.
    payload = checkpoint._load()

    assert payload["sequence"] == 1

    # The old checkpoint is still a valid
    # prefix of the audit chain.
    assert checkpoint.verify()["verified"] is True


# ---------------------------------------------------------
# Test 2: Crash after os.replace()
# ---------------------------------------------------------


def test_crash_after_replace(env):

    crash(
        env,
        "AFTER_REPLACE",
    )

    repo = RenderJobRepository(env[0])

    checkpoint = MonotonicCheckpoint(
        repo,
        env[1],
    )

    # New checkpoint must survive process termination.
    payload = checkpoint._load()

    assert payload["sequence"] == 2

    # The SQLite monotonic state may still be
    # at sequence 1 because the process crashed
    # before committing its SQLite transaction.

    # Settlement must remain disabled.
    result = checkpoint.verify()

    assert result["safe_to_settle"] is False
