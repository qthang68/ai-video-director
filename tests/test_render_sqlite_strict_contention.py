"""
V3 Strict SQLite Lock Contention Tests.

Tests:
- Real SQLite write-lock contention
- Holder crash
- Lock recovery
- Transaction rollback
- Concurrent writer completion

Windows compatible.
"""

from __future__ import annotations

import sqlite3
import subprocess
import sys
import time

import pytest

HOLDER = """
import sqlite3
import sys
import time

from pathlib import Path

database = sys.argv[1]
ready = Path(sys.argv[2])

db = sqlite3.connect(
    database,
    timeout=30,
    isolation_level=None,
)

db.execute("PRAGMA busy_timeout=30000")

db.execute("BEGIN IMMEDIATE")

db.execute(
    "INSERT INTO lock_probe VALUES ('holder-uncommitted')"
)

ready.write_text("LOCK_HELD")

while True:
    time.sleep(1)
"""


WRITER = """
import sqlite3
import sys

from pathlib import Path

database = sys.argv[1]
ready = Path(sys.argv[2])
writer_id = sys.argv[3]

db = sqlite3.connect(
    database,
    timeout=30,
    isolation_level=None,
)

db.execute("PRAGMA busy_timeout=30000")

ready.write_text("ATTEMPTING_LOCK")

db.execute("BEGIN IMMEDIATE")

db.execute(
    "INSERT INTO lock_probe VALUES (?)",
    (writer_id,),
)

db.execute("COMMIT")
"""


@pytest.fixture
def env(tmp_path):

    database = tmp_path / "strict.sqlite3"

    with sqlite3.connect(database) as db:
        db.execute("PRAGMA journal_mode=WAL")

        db.execute(
            """
            CREATE TABLE lock_probe (
                value TEXT PRIMARY KEY
            )
            """
        )

    return database, tmp_path


def wait_signal(path, timeout=15):

    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        if path.exists():
            return

        time.sleep(0.05)

    raise AssertionError(f"Missing signal: {path}")


def run_contention(env):

    database, root = env

    holder_ready = root / "holder.ready"

    holder = subprocess.Popen(
        [
            sys.executable,
            "-c",
            HOLDER,
            str(database),
            str(holder_ready),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )

    writers = []

    try:
        wait_signal(holder_ready)

        for index in range(3):
            ready = root / f"writer-{index}.ready"

            process = subprocess.Popen(
                [
                    sys.executable,
                    "-c",
                    WRITER,
                    str(database),
                    str(ready),
                    f"writer-{index}",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )

            writers.append((process, ready))

        for process, ready in writers:
            wait_signal(ready)

        # Holder still owns the SQLite write lock.
        assert holder.poll() is None

        # Kill holder while writers attempt BEGIN IMMEDIATE.
        holder.kill()
        holder.communicate(timeout=5)

        results = []

        for process, _ in writers:
            _, stderr = process.communicate(timeout=35)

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

        holder.communicate()

        for process, _ in writers:
            if process.poll() is None:
                process.kill()

            process.communicate()


def rows(env):

    with sqlite3.connect(env[0]) as db:
        return [
            row[0] for row in db.execute("SELECT value FROM lock_probe ORDER BY value")
        ]


def test_three_writers_complete_after_crash(env):

    results = run_contention(env)

    assert len(results) == 3

    assert all(result["returncode"] == 0 for result in results)


def test_uncommitted_holder_rolled_back(env):

    run_contention(env)

    assert "holder-uncommitted" not in rows(env)


def test_all_writer_records_persist(env):

    run_contention(env)

    assert rows(env) == [
        "writer-0",
        "writer-1",
        "writer-2",
    ]


def test_sqlite_integrity_after_crash(env):

    run_contention(env)

    with sqlite3.connect(env[0]) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_wal_mode_preserved(env):

    run_contention(env)

    with sqlite3.connect(env[0]) as db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_unique_constraint_preserved(env):

    run_contention(env)

    with sqlite3.connect(env[0]) as db, pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO lock_probe VALUES ('writer-0')")


def test_reopen_database_after_crash(env):

    run_contention(env)

    with sqlite3.connect(env[0]) as db:
        count = db.execute("SELECT COUNT(*) FROM lock_probe").fetchone()[0]

    assert count == 3


def test_no_uncommitted_data_after_restart(env):

    run_contention(env)

    assert "holder-uncommitted" not in rows(env)

    assert len(rows(env)) == 3
