import sqlite3
import subprocess
import sys
import time

import pytest

CHILD = """
import sqlite3
import sys
import time

from pathlib import Path

db_path = sys.argv[1]
ready_path = sys.argv[2]
mode = sys.argv[3]

db = sqlite3.connect(
    db_path,
    isolation_level=None,
)

db.execute("BEGIN IMMEDIATE")

db.execute(
    "UPDATE reservation SET state='SETTLED'"
)

db.execute(
    "INSERT INTO consumption VALUES ('receipt-1')"
)

if mode == "commit":
    db.execute("COMMIT")

Path(ready_path).write_text("ready")

while True:
    time.sleep(1)
"""


@pytest.fixture
def database(tmp_path):

    path = tmp_path / "crash.sqlite3"

    with sqlite3.connect(path) as db:
        db.execute(
            """
            CREATE TABLE reservation (
                state TEXT NOT NULL
            )
            """
        )

        db.execute(
            """
            CREATE TABLE consumption (
                receipt_id TEXT PRIMARY KEY
            )
            """
        )

        db.execute(
            """
            INSERT INTO reservation
            VALUES ('RESERVED')
            """
        )

    return path


def crash(database, tmp_path, mode):

    ready = tmp_path / f"{mode}.ready"

    process = subprocess.Popen(
        [
            sys.executable,
            "-c",
            CHILD,
            str(database),
            str(ready),
            mode,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )

    try:
        deadline = time.monotonic() + 15

        while (
            not ready.exists()
            and process.poll() is None
            and time.monotonic() < deadline
        ):
            time.sleep(0.05)

        assert ready.exists()

    finally:
        if process.poll() is None:
            process.kill()

        process.communicate(timeout=5)


def inspect(database):

    with sqlite3.connect(database) as db:
        state = db.execute("SELECT state FROM reservation").fetchone()[0]

        count = db.execute("SELECT COUNT(*) FROM consumption").fetchone()[0]

    return state, count


def test_crash_before_commit(database, tmp_path):

    crash(database, tmp_path, "open")

    assert inspect(database) == (
        "RESERVED",
        0,
    )


def test_crash_after_commit(database, tmp_path):

    crash(database, tmp_path, "commit")

    assert inspect(database) == (
        "SETTLED",
        1,
    )
