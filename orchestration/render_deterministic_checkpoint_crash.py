"""Test-only deterministic SQLite/anchor crash boundaries; no paid authorization."""

import os
import sqlite3
from pathlib import Path

from orchestration.render_atomic_checkpoint_recovery import AtomicCheckpointRecovery
from orchestration.render_replay_ledger_integrity import digest

STAGES = ("BEFORE_COMMIT", "AFTER_COMMIT", "BEFORE_ANCHOR", "AFTER_ANCHOR")


def worker(database, anchor, key, stage, signal):
    if stage not in STAGES:
        raise ValueError("Invalid stage")
    ledger = AtomicCheckpointRecovery(database, anchor, key)
    db = sqlite3.connect(database, isolation_level=None)
    db.execute("BEGIN IMMEDIATE")
    head = digest("0" * 64, "one")
    db.execute("INSERT INTO replay_audit VALUES (?,?,?,?)", (1, "one", "0" * 64, head))
    if stage == "BEFORE_COMMIT":
        Path(signal).write_text(stage)
        os._exit(93)
    db.execute("COMMIT")
    if stage in ("AFTER_COMMIT", "BEFORE_ANCHOR"):
        Path(signal).write_text(stage)
        os._exit(93)
    ledger.atomic_anchor(1, head)
    Path(signal).write_text(stage)
    os._exit(93)
