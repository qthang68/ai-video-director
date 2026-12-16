"""Isolated SQLite lock contention and crash injection; never authorizes production."""

import sqlite3
import time
from pathlib import Path

EXIT_CODE = 93


def initialize(database):
    with sqlite3.connect(database) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE IF NOT EXISTS replay_probe(identity TEXT PRIMARY KEY)")


def holder(database, ready, stage):
    db = sqlite3.connect(database, timeout=20, isolation_level=None)
    db.execute("BEGIN IMMEDIATE")
    db.execute("INSERT INTO replay_probe VALUES ('same')")
    if stage == "after":
        db.execute("COMMIT")
    Path(ready).write_text("held", encoding="utf-8")
    while True:
        time.sleep(0.1)


def contender(database, started, identity="same"):
    db = sqlite3.connect(database, timeout=20, isolation_level=None)
    try:
        Path(started).write_text("attempting", encoding="utf-8")
        db.execute("BEGIN IMMEDIATE")
        try:
            db.execute("INSERT INTO replay_probe VALUES (?)", (identity,))
            db.execute("COMMIT")
            return "accepted"
        except sqlite3.IntegrityError:
            db.execute("ROLLBACK")
            return "replay"
    finally:
        db.close()
