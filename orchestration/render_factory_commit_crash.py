"""Test-only crash injection into FactoryArtifactBinding's actual replay transaction.
Never use this subclass in production. No external provider calls.
"""

import os

from orchestration.render_factory_artifact_integration import (
    FactoryArtifactBinding,
)


class CrashInjectedFactoryBinding(FactoryArtifactBinding):
    def __init__(
        self,
        database,
        factory,
        *,
        crash_stage=None,
    ):
        if crash_stage not in (
            None,
            "BEFORE_COMMIT",
            "AFTER_COMMIT",
        ):
            raise ValueError("Invalid crash stage")

        # Initialize before parent constructor calls self._db().
        self.crash_stage = crash_stage

        super().__init__(database, factory)

    def _db(self):
        # Use a connection proxy to intercept the real INSERT and COMMIT.
        return _CrashConnection(super()._db(), self.crash_stage)


class _CrashConnection:
    def __init__(self, connection, stage):
        self.connection = connection
        self.stage = stage
        self.inserted = False

    def execute(self, sql, parameters=()):
        result = self.connection.execute(sql, parameters)
        if sql.lstrip().upper().startswith("INSERT INTO USED_ARTIFACTS"):
            self.inserted = True
        return result

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is not None:
            self.connection.rollback()
            self.connection.close()
            return False
        if self.inserted and self.stage == "BEFORE_COMMIT":
            os._exit(93)
        self.connection.commit()
        if self.inserted and self.stage == "AFTER_COMMIT":
            os._exit(93)
        self.connection.close()
        return False
