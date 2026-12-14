"""Streamlit v2.6.4 Safe Submit: one-shot dispatch, persistent lock, explicit review."""

import streamlit as st

from batch_render_service import preview_batch, render_batch
from persistent_batch_lock import read_lock
from persistent_batch_state import acknowledge
from persistent_batch_state import read as read_state


def _submit(project_name):
    state = st.session_state
    prefix = "safe_batch_" + project_name
    if state.get(prefix + "_phase", "IDLE") != "IDLE":
        return
    state[prefix + "_phase"] = "SUBMITTED"
    state[prefix + "_ticket"] = state.get(prefix + "_preview")


def show_batch_render(project):
    name = project.name
    prefix = "safe_batch_" + name
    phase_key = prefix + "_phase"
    if phase_key not in st.session_state:
        st.session_state[phase_key] = "IDLE"
    st.subheader("Batch Render v2.6.1 - Safe Submit")
    lock = read_lock(project)
    durable = read_state(project)
    if durable is not None:
        st.warning("Persistent batch state: " + durable["phase"])
        st.json(durable)
        if (
            durable["phase"] in ("COMPLETED", "FAILED", "REVIEW_REQUIRED")
            and lock is None
        ):
            if st.button("Acknowledge inspected batch", key=prefix + "_durable_ack"):
                acknowledge(project)
                st.session_state[phase_key] = "IDLE"
                st.session_state.pop(prefix + "_preview", None)
                st.rerun()

    phase = st.session_state[phase_key]
    if lock is not None:
        st.error("LOCKED: Inspect the previous batch before another paid request.")
        st.json(lock)
    elif phase == "RUNNING":
        st.warning(
            "RUNNING: Batch request already submitted. Do not refresh or resubmit."
        )
    elif phase in ("COMPLETED", "FAILED", "REVIEW_REQUIRED"):
        st.info(
            "Last batch: " + phase + ". Review results before starting another batch."
        )
    else:
        st.success("READY: No persistent batch lock")

    if phase in ("COMPLETED", "FAILED", "REVIEW_REQUIRED"):
        report = st.session_state.get(prefix + "_result")
        if report is not None:
            st.json(report)
        st.warning(
            "Before retrying a failed request, inspect interaction_id and video_jobs.json."
        )
        if st.button(
            "Acknowledge and return to preview",
            key=prefix + "_ack",
            disabled=lock is not None,
        ):
            st.session_state[phase_key] = "IDLE"
            st.session_state.pop(prefix + "_preview", None)
            st.session_state.pop(prefix + "_ticket", None)
            st.rerun()
        return

    if phase in ("SUBMITTED", "RUNNING"):
        ticket = st.session_state.get(prefix + "_ticket")
        if phase == "RUNNING":
            st.warning("Batch is already running. A second submission is blocked.")
            return
        st.session_state[phase_key] = "RUNNING"
        status = st.status("RUNNING: Batch submitted", expanded=True)
        bar = st.progress(0)
        try:
            if not ticket or lock is not None:
                raise RuntimeError("Missing preview or persistent lock exists")

            def progress(done, total, item):
                bar.progress(done / total)
                status.write(
                    f"{done}/{total}: {item['job_id']} - {'COMPLETED' if item['success'] else 'FAILED'}"
                )

            report = render_batch(
                name,
                ticket["mode"],
                ticket["limit"],
                authorize_paid_requests=True,
                backup_invalid=ticket["backup_invalid"],
                expected_job_ids=ticket["ids"],
                stop_on_error=True,
                on_progress=progress,
            )
            st.session_state[prefix + "_result"] = report
            final = "FAILED" if report["failed"] else "COMPLETED"
            st.session_state[phase_key] = final
            status.update(
                label=final, state="error" if report["failed"] else "complete"
            )
            st.json(report)
        except Exception as exc:
            st.session_state[phase_key] = "REVIEW_REQUIRED"
            st.session_state[prefix + "_result"] = {"error": str(exc)}
            status.update(label="REVIEW REQUIRED", state="error")
            st.error(str(exc))
        return

    mode = st.radio(
        "Queue mode", ["pending", "failed"], horizontal=True, key=prefix + "_mode"
    )
    limit = st.number_input(
        "Maximum scenes", min_value=1, max_value=3, value=1, key=prefix + "_limit"
    )
    if st.button("Preview Batch (Dry Run)", key=prefix + "_preview_button"):
        try:
            st.session_state[prefix + "_preview"] = preview_batch(
                name, mode, int(limit)
            )
        except Exception as exc:
            st.error(str(exc))
            st.session_state.pop(prefix + "_preview", None)
    preview = st.session_state.get(prefix + "_preview")
    if not preview:
        return
    if preview["mode"] != mode or preview["limit"] != limit:
        st.warning("Settings changed. Preview again.")
        return
    selected = preview["selected"]
    st.write("Selected scenes:", len(selected))
    st.write("Maximum paid requests:", preview["request_count_max"])
    if selected:
        st.dataframe(selected, use_container_width=True, hide_index=True)
    if not selected or any("preflight_error" in x for x in selected):
        return
    invalid = any(x.get("existing_video") == "INVALID" for x in selected)
    backup = st.checkbox(
        "Back up invalid MP4", disabled=not invalid, key=prefix + "_backup"
    )
    consent = st.checkbox(
        "I authorize up to the displayed number of paid requests",
        key=prefix + "_consent",
    )
    phrase = st.text_input("Type BATCH to confirm", key=prefix + "_phrase")
    allowed = (
        lock is None
        and durable is None
        and consent
        and phrase == "BATCH"
        and (not invalid or backup)
    )
    st.session_state[prefix + "_preview"] = preview
    if allowed:
        st.session_state[prefix + "_preview"] = dict(
            preview, ids=[x["job_id"] for x in selected], backup_invalid=backup
        )
    if allowed:
        st.button(
            "Start Batch Render",
            type="primary",
            key=prefix + "_start",
            on_click=_submit,
            args=(name,),
            use_container_width=True,
        )
    else:
        st.button(
            "Start Batch Render",
            disabled=True,
            key=prefix + "_start_disabled",
            use_container_width=True,
        )
