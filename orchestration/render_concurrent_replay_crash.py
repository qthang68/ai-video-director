"""SQLite crash-and-contention probe, isolated from production billing."""

import os
import sqlite3
from pathlib import Path

EXIT_CODE = 93


def initialize(path):
    with sqlite3.connect(path, timeout=20) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS replay_probe (identity TEXT PRIMARY KEY)"
        )


def holder(path, stage, signal):
    db = sqlite3.connect(path, timeout=20, isolation_level=None)
    db.execute("BEGIN IMMEDIATE")
    db.execute("INSERT INTO replay_probe VALUES ('same')")
    if stage == "after":
        db.execute("COMMIT")
    Path(signal).write_text(stage, encoding="utf-8")
    os._exit(EXIT_CODE)


def contender(path):
    try:
        with sqlite3.connect(path, timeout=20) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT INTO replay_probe VALUES ('same')")
        return "accepted"
    except sqlite3.IntegrityError:
        return "replay"
