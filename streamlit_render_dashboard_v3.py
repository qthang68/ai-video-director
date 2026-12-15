"""C7 read-only Render Orchestrator dashboard. Pass a trusted SQLite path.
Never creates a database or executes mutations. Missing tables are reported.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import streamlit as st

STATES = (
    "PENDING",
    "QUEUED",
    "SUBMITTING",
    "RUNNING",
    "DOWNLOADING",
    "VALIDATING",
    "COMPLETED",
    "RETRY_WAITING",
    "FAILED",
    "CANCELLED",
)


def read_dashboard(database: str | Path, project_id: str) -> dict:
    path = Path(database)
    if not path.is_file():
        return {"available": False, "reason": "SQLite database not found"}
    if not isinstance(project_id, str) or not project_id.strip():
        return {"available": False, "reason": "Project ID is required"}
    # SQLite URI mode=ro prevents creating or modifying database.
    uri = path.resolve().as_uri() + "?mode=ro"
    try:
        with sqlite3.connect(uri, uri=True, timeout=3) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            jobs = [
                dict(x)
                for x in db.execute(
                    """SELECT job_id,scene_id,provider,model,status,priority,
                attempt_count,max_attempts,updated_at FROM render_jobs WHERE project_id=?
                ORDER BY priority,created_at,job_id LIMIT 1000""",
                    (project_id,),
                )
            ]
            counts = {s: 0 for s in STATES}
            for row in db.execute(
                "SELECT status,COUNT(*) n FROM render_jobs WHERE project_id=? GROUP BY status",
                (project_id,),
            ):
                counts[row["status"]] = row["n"]

            def table_exists(name):
                return bool(
                    db.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                        (name,),
                    ).fetchone()
                )

            leases = []
            if table_exists("render_job_leases"):
                leases = [
                    dict(x)
                    for x in db.execute(
                        """SELECT l.job_id,l.worker_id,l.expires_at,j.status
                    FROM render_job_leases l JOIN render_jobs j ON j.job_id=l.job_id
                    WHERE j.project_id=? ORDER BY l.expires_at LIMIT 1000""",
                        (project_id,),
                    )
                ]
            retries = []
            if table_exists("retry_schedule"):
                retries = [
                    dict(x)
                    for x in db.execute(
                        """SELECT r.job_id,r.next_retry_at,r.error_code
                    FROM retry_schedule r JOIN render_jobs j ON j.job_id=r.job_id
                    WHERE j.project_id=? ORDER BY r.next_retry_at LIMIT 1000""",
                        (project_id,),
                    )
                ]
            alerts = []
            if table_exists("render_recovery_events"):
                alerts = [
                    dict(x)
                    for x in db.execute(
                        """SELECT e.job_id,e.event_type,e.recorded_at
                    FROM render_recovery_events e JOIN render_jobs j ON j.job_id=e.job_id
                    WHERE j.project_id=? ORDER BY e.id DESC LIMIT 100""",
                        (project_id,),
                    )
                ]
            costs = []
            if table_exists("cost_reservations"):
                costs = [
                    dict(x)
                    for x in db.execute(
                        """SELECT job_id,reserved,actual,state,utc_day
                    FROM cost_reservations WHERE project_id=? ORDER BY created_at DESC LIMIT 1000""",
                        (project_id,),
                    )
                ]
            return {
                "available": True,
                "jobs": jobs,
                "counts": counts,
                "leases": leases,
                "retries": retries,
                "alerts": alerts,
                "costs": costs,
            }
    except (sqlite3.Error, OSError) as exc:
        return {"available": False, "reason": f"SQLite read failed: {exc}"}


def show_render_dashboard_v3(
    project_id: str, database: str | Path = "data/render_jobs_v3.sqlite3"
) -> None:
    st.subheader("Render Dashboard V3")
    st.caption(f"Project: {project_id} | Read-only monitoring")
    data = read_dashboard(database, project_id)
    if not data["available"]:
        st.info(data["reason"])
        return
    counts = data["counts"]
    a, b, c, d = st.columns(4)
    a.metric("Total", sum(counts.values()))
    b.metric("Queued", counts["QUEUED"])
    c.metric(
        "Running",
        sum(counts[s] for s in ("SUBMITTING", "RUNNING", "DOWNLOADING", "VALIDATING")),
    )
    d.metric("Completed", counts["COMPLETED"])
    for title, key in [
        ("Jobs (first 1000)", "jobs"),
        ("Worker leases", "leases"),
        ("Retry schedule", "retries"),
        ("Recovery alerts", "alerts"),
        ("Cost reservations", "costs"),
    ]:
        st.markdown("#### " + title)
        if data[key]:
            st.dataframe(data[key], hide_index=True)
        else:
            st.caption("No records")
