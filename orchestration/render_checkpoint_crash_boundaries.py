"""Test-only subprocess crash probes. Never approve reconciliation automatically."""

import os
import sqlite3

from orchestration.render_atomic_checkpoint_recovery import AtomicCheckpointRecovery
from orchestration.render_replay_ledger_integrity import digest

EXIT_CODE = 93


def inject(database, anchor, key, stage):
    if stage not in {
        "BEFORE_COMMIT",
        "AFTER_COMMIT",
        "BEFORE_REPLACE",
        "AFTER_REPLACE",
    }:
        raise ValueError("Unknown stage")
    ledger = AtomicCheckpointRecovery(database, anchor, key)
    with sqlite3.connect(database, isolation_level=None) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "INSERT INTO replay_audit VALUES (?,?,?,?)",
            (1, "one", "0" * 64, digest("0" * 64, "one")),
        )
        if stage == "BEFORE_COMMIT":
            os._exit(EXIT_CODE)
        db.execute("COMMIT")
    if stage == "AFTER_COMMIT":
        os._exit(EXIT_CODE)
    head = digest("0" * 64, "one")
    if stage == "BEFORE_REPLACE":
        os._exit(EXIT_CODE)
    ledger.atomic_anchor(1, head)
    os._exit(EXIT_CODE)
