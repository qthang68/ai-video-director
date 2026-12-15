"""C6 Cost Guard: SQLite-transactional USD reservations and settlement.
No provider calls. Money is represented by Decimal strings, never float.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from orchestration.render_job_repository import JobRepositoryError, RenderJobRepository


class CostGuardError(JobRepositoryError):
    pass


def money(value):
    if isinstance(value, (float, bool)):
        raise CostGuardError("Use decimal strings, not floats or bools")
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise CostGuardError("Invalid monetary value") from exc
    if not amount.is_finite() or amount < 0 or amount.as_tuple().exponent < -2:
        raise CostGuardError(
            "USD must be finite, nonnegative, at most 2 decimal places"
        )
    return amount


class RenderCostGuard:
    def __init__(self, repo: RenderJobRepository):
        self.repo = repo
        with repo.connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS cost_limits (
                project_id TEXT PRIMARY KEY, project_budget TEXT NOT NULL,
                daily_budget TEXT NOT NULL, per_job_budget TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS cost_reservations (
                job_id TEXT PRIMARY KEY REFERENCES render_jobs(job_id),
                project_id TEXT NOT NULL, utc_day TEXT NOT NULL,
                reserved TEXT NOT NULL, actual TEXT,
                state TEXT NOT NULL CHECK(state IN ('RESERVED','SETTLED','RELEASED')),
                created_at TEXT NOT NULL)""")

    def set_limits(self, project_id, *, project_budget, daily_budget, per_job_budget):
        amounts = [money(v) for v in (project_budget, daily_budget, per_job_budget)]
        if not project_id or any(v <= 0 for v in amounts):
            raise CostGuardError("Project and positive limits required")
        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                """INSERT INTO cost_limits VALUES (?,?,?,?) ON CONFLICT(project_id)
                DO UPDATE SET project_budget=excluded.project_budget,daily_budget=excluded.daily_budget,
                per_job_budget=excluded.per_job_budget""",
                (project_id, *map(str, amounts)),
            )

    def reserve(self, job_id, estimated_cost, *, confirmed=False, utc_day=None):
        estimate = money(estimated_cost)
        if estimate <= 0 or confirmed is not True:
            raise CostGuardError(
                "Positive estimate and explicit paid confirmation required"
            )
        day = utc_day or datetime.now(UTC).date().isoformat()
        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            job = db.execute(
                "SELECT project_id,status FROM render_jobs WHERE job_id=?", (job_id,)
            ).fetchone()
            if not job or job["status"] not in ("PENDING", "QUEUED"):
                raise CostGuardError("Job missing or already in flight")
            existing = db.execute(
                "SELECT * FROM cost_reservations WHERE job_id=?", (job_id,)
            ).fetchone()
            if existing:
                if (
                    existing["state"] == "RESERVED"
                    and money(existing["reserved"]) == estimate
                ):
                    return dict(existing)
                raise CostGuardError("Reservation already finalized or differs")
            limits = db.execute(
                "SELECT * FROM cost_limits WHERE project_id=?", (job["project_id"],)
            ).fetchone()
            if not limits or estimate > money(limits["per_job_budget"]):
                raise CostGuardError("Missing limits or per-job budget exceeded")
            rows = db.execute(
                "SELECT * FROM cost_reservations WHERE project_id=?",
                (job["project_id"],),
            ).fetchall()

            def exposure(row):
                return (
                    money(
                        row["actual"] if row["state"] == "SETTLED" else row["reserved"]
                    )
                    if row["state"] != "RELEASED"
                    else Decimal(0)
                )

            total = sum((exposure(r) for r in rows), Decimal(0))
            daily = sum((exposure(r) for r in rows if r["utc_day"] == day), Decimal(0))
            if total + estimate > money(
                limits["project_budget"]
            ) or daily + estimate > money(limits["daily_budget"]):
                raise CostGuardError("Project or daily budget exceeded")
            db.execute(
                "INSERT INTO cost_reservations VALUES (?,?,?,?,?,?,?)",
                (
                    job_id,
                    job["project_id"],
                    day,
                    str(estimate),
                    None,
                    "RESERVED",
                    datetime.now(UTC).isoformat(),
                ),
            )
            return dict(
                db.execute(
                    "SELECT * FROM cost_reservations WHERE job_id=?", (job_id,)
                ).fetchone()
            )

    def settle(self, job_id, actual_cost):
        actual = money(actual_cost)
        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM cost_reservations WHERE job_id=?", (job_id,)
            ).fetchone()
            if not row or row["state"] != "RESERVED":
                raise CostGuardError("No active reservation")
            if actual > money(row["reserved"]):
                raise CostGuardError(
                    "Actual exceeds reservation; manual reconciliation required"
                )
            db.execute(
                "UPDATE cost_reservations SET actual=?,state='SETTLED' WHERE job_id=?",
                (str(actual), job_id),
            )

    def release(self, job_id):
        with self.repo.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT state FROM cost_reservations WHERE job_id=?", (job_id,)
            ).fetchone()
            if not row or row["state"] != "RESERVED":
                raise CostGuardError("No active reservation")
            db.execute(
                "UPDATE cost_reservations SET state='RELEASED' WHERE job_id=?",
                (job_id,),
            )
