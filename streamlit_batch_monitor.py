"""Read-only Streamlit Batch Monitor v2.6.3."""
# 3. Chức năng Monitor
# Batch Status: RUNNING, COMPLETED, FAILED.
# Persistent Lock: READY hoặc LOCKED.
# Scene Status: Đọc từ video_jobs.json.
# MP4 Validation: Kiểm tra bằng FFprobe.
# Interaction ID: Hiển thị mã request.
# Video Preview: Phát MP4 hợp lệ.
# Refresh Monitor: Đọc lại kết quả, không gọi Gemini API.
# State Mismatch: Cảnh báo khi trạng thái batch và job không đồng bộ.

import streamlit as st

from batch_render_monitor import monitor_batch


def show_batch_monitor(project):
    st.subheader("Batch Render Monitor v2.6.3")
    st.caption(
        "Read-only monitoring. Refresh does not submit Gemini requests or modify jobs."
    )
    if st.button("Refresh Monitor", key="monitor_refresh_" + project.name):
        st.rerun()
    try:
        report = monitor_batch(project.name)
    except (OSError, ValueError, RuntimeError) as exc:
        st.error(f"Monitor unavailable: {exc}")
        return
    state = report["batch_state"] or {}
    lock = report["lock"]
    a, b, c = st.columns(3)
    a.metric("Batch phase", state.get("phase", "NONE"))
    b.metric("Persistent lock", "LOCKED" if lock else "READY")
    c.metric("Scenes inspected", len(report["scenes"]))
    if report["warnings"]:
        for warning in report["warnings"]:
            st.warning(warning)
    if report["requires_review"]:
        st.error(
            "Review required before any new paid request. Monitor does not clear locks."
        )
    with st.expander("Batch state and lock details"):
        st.json({"batch_state": state, "lock": lock})
    if not report["scenes"]:
        st.info("No scene records available.")
        return
    st.dataframe(
        [
            {
                "Scene": r["job_id"],
                "Job": r["job_status"],
                "MP4": r["video_status"],
                "Interaction ID": r["interaction_id"] or "",
            }
            for r in report["scenes"]
        ],
        use_container_width=True,
        hide_index=True,
    )
    choices = [r["job_id"] for r in report["scenes"]]
    choice = st.selectbox("Inspect video", choices, key="monitor_scene_" + project.name)
    row = next(r for r in report["scenes"] if r["job_id"] == choice)
    if row["interaction_id"]:
        st.code(row["interaction_id"])
    if row["last_error"]:
        st.error(str(row["last_error"]))
    if row["video_status"] == "VALID":
        st.json(row["media_info"])
        st.video(row["video_path"])
    else:
        st.info("No validated MP4 available for preview.")
