"""Crash injection against an isolated SQLite replay ledger. No paid operations."""

import os
import sqlite3
from pathlib import Path

EXIT_CODE = 93


def initialize(database):
    with sqlite3.connect(database, timeout=20) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS replay_crash_probe (identity TEXT PRIMARY KEY)"
        )


def crash_worker(database, identity, stage, ready):
    db = sqlite3.connect(database, timeout=20, isolation_level=None)
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute("INSERT INTO replay_crash_probe(identity) VALUES (?)", (identity,))
        if stage == "before":
            Path(ready).write_text("before", encoding="utf-8")
            os._exit(EXIT_CODE)
        db.execute("COMMIT")
        if stage == "after":
            Path(ready).write_text("after", encoding="utf-8")
            os._exit(EXIT_CODE)
        raise ValueError("Unknown crash stage")
    finally:
        db.close()


def record(database, identity):
    try:
        with sqlite3.connect(database, timeout=20) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "INSERT INTO replay_crash_probe(identity) VALUES (?)", (identity,)
            )
        return "accepted"
    except sqlite3.IntegrityError:
        return "replay"
