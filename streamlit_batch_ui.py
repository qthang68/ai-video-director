"""Batch Render v2.6.5: safe submit and actionable safety guidance."""
# 2. Những cải tiến chính
# Chức năng	Trạng thái
# Smart Safety Guidance	✅
# Hiển thị lý do Start bị khóa	✅
# Acknowledge ngay trong Batch Render	✅
# Xem kết quả batch trước	✅
# Lưu Batch History trước Acknowledge	✅
# Persistent Batch Lock	✅
# Persistent Batch State	✅
# Safe Submit chống nhấn lặp	✅
# Progress Tracking	✅
# Giới hạn tối đa 3 scene	✅
# 3. Giao diện khi có batch cũ
# Nếu batch trước đã hoàn thành:
# Previous batch: COMPLETED
# Bạn sẽ thấy:
# Review previous batch results: Xem kết quả.
# I inspected the previous batch results: Xác nhận đã kiểm tra.
# Acknowledge inspected batch: Lưu lịch sử và xác nhận batch cũ.
# Preview Batch: Xem lại danh sách scene.
# Start Batch Render: Chỉ bật khi đủ điều kiện an toàn.
# Nếu vẫn có Persistent Lock, hệ thống sẽ không cho Acknowledge.

# Những cải tiến
# Sau khi nhấn Start Batch Render:
# 🔄 Hiển thị RENDERING IN PROGRESS.
# 🔒 Khóa thao tác gửi batch lần hai.
# Hiển thị tên project.
# Hiển thị danh sách scene đang xử lý.
# Hiển thị số request tối đa.
# Hiển thị thanh tiến độ.
# Cập nhật kết quả sau mỗi scene.

import streamlit as st

from batch_render_service import preview_batch, render_batch
from persistent_batch_lock import read_lock
from persistent_batch_state import acknowledge
from persistent_batch_state import read as read_state


def _submit(name):
    prefix = "safe_batch_" + name
    if st.session_state.get(prefix + "_phase", "IDLE") != "IDLE":
        return
    ticket = st.session_state.get(prefix + "_ticket")
    if ticket and ticket.get("confirmed"):
        st.session_state[prefix + "_phase"] = "SUBMITTED"


def show_batch_render(project):
    name = project.name
    prefix = "safe_batch_" + name
    phase_key = prefix + "_phase"
    st.session_state.setdefault(phase_key, "IDLE")
    phase = st.session_state[phase_key]
    lock = read_lock(project)
    durable = read_state(project)
    st.subheader("Batch Render v2.6.5 | Safe Submit")
    st.caption(f"Active project: {name}. Paid requests require explicit authorization.")

    if lock:
        st.error(
            "LOCKED: A previous batch may still be active. Do not retry or delete the lock."
        )
        st.json(lock)
    if durable:
        state = durable.get("phase", "UNKNOWN")
        st.warning(f"Previous batch: {state}")
        with st.expander(
            "Review previous batch results", expanded=state != "COMPLETED"
        ):
            st.json(durable)
        if state in ("COMPLETED", "FAILED", "REVIEW_REQUIRED") and lock is None:
            st.info(
                "Inspect job status, video and interaction IDs. Then acknowledge to archive history and unlock the next preview."
            )
            reviewed = st.checkbox(
                "I inspected the previous batch results", key=prefix + "_reviewed"
            )
            if st.button(
                "Acknowledge inspected batch",
                disabled=not reviewed,
                key=prefix + "_ack",
            ):
                try:
                    acknowledge(project)
                    st.session_state[phase_key] = "IDLE"
                    st.session_state.pop(prefix + "_preview", None)
                    st.session_state.pop(prefix + "_ticket", None)
                    st.success("Previous batch archived and acknowledged.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Acknowledge blocked: {exc}")
        else:
            st.error("Acknowledgement disabled: active or uncertain batch/lock.")
    if (
        phase in ("COMPLETED", "FAILED", "REVIEW_REQUIRED")
        and durable is None
        and lock is None
    ):
        st.session_state[phase_key] = "IDLE"
        phase = "IDLE"
    if phase == "RUNNING":
        st.warning(
            "🔄 RENDERING IN PROGRESS | Request already submitted. Start is locked. Check Batch Monitor for persisted results."
        )
        return
    if phase == "SUBMITTED":
        ticket = st.session_state.get(prefix + "_ticket")
        st.session_state[phase_key] = "RUNNING"
        st.warning(
            "🔄 RENDERING IN PROGRESS | Start Batch Render is locked. Do not click again or refresh during an active request."
        )
        st.write("Project:", name)
        st.write("Scenes:", ", ".join(ticket.get("ids", [])) if ticket else "Unknown")
        st.write("Maximum requests:", len(ticket.get("ids", [])) if ticket else 0)
        box = st.status("🔄 RUNNING | Gemini request in progress", expanded=True)
        box.write(
            "Submitting sequentially. Results will appear below after each scene finishes."
        )
        bar = st.progress(0, text="0 scenes completed")
        try:
            if not ticket or lock or durable:
                raise RuntimeError(
                    "Batch ticket missing or project locked; inspect state before retrying"
                )

            def progress(done, total, item):
                bar.progress(done / total, text=f"{done}/{total} scenes processed")
                box.write(
                    f"{done}/{total}: {item['job_id']} - {'OK' if item['success'] else 'FAILED'}"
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
            st.session_state[phase_key] = "FAILED" if report["failed"] else "COMPLETED"
            box.update(
                label=st.session_state[phase_key],
                state="error" if report["failed"] else "complete",
            )
            st.json(report)
        except Exception as exc:
            st.session_state[phase_key] = "REVIEW_REQUIRED"
            box.update(label="REVIEW REQUIRED", state="error")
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
            st.error(f"Preview failed: {exc}")
            st.session_state.pop(prefix + "_preview", None)
    preview = st.session_state.get(prefix + "_preview")
    if not preview:
        st.info("Preview the batch before confirming paid requests.")
        return
    if preview["mode"] != mode or preview["limit"] != int(limit):
        st.warning("Settings changed. Preview again.")
        return
    selected = preview["selected"]
    st.write("Selected scenes:", len(selected))
    st.write("Maximum paid requests:", preview["request_count_max"])
    if selected:
        st.dataframe(selected, hide_index=True, use_container_width=True)
    if not selected:
        st.info("No eligible scenes.")
        return
    if any("preflight_error" in x for x in selected):
        st.error("Resolve preflight errors before rendering.")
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
        and phase == "IDLE"
        and consent
        and phrase == "BATCH"
        and (not invalid or backup)
    )
    if lock:
        st.error(
            "Start disabled: Persistent Lock exists. Inspect the running/previous batch."
        )
    elif durable:
        st.warning(
            "Start disabled: Acknowledge inspected batch above after reviewing its results."
        )
    elif not consent:
        st.info("Start disabled: Confirm API charges.")
    elif phrase != "BATCH":
        st.info("Start disabled: Type BATCH exactly.")
    elif invalid and not backup:
        st.warning("Start disabled: Confirm backup of invalid MP4.")
    elif allowed:
        st.success("Safety checks passed. Ready to submit the displayed batch once.")
    st.session_state[prefix + "_ticket"] = dict(
        mode=mode,
        limit=int(limit),
        ids=[x["job_id"] for x in selected],
        backup_invalid=backup,
        confirmed=bool(allowed),
    )
    st.button(
        "Start Batch Render",
        type="primary",
        disabled=not allowed,
        key=prefix + "_start",
        on_click=_submit,
        args=(name,),
    )
