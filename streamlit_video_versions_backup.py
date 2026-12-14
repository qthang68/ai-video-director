"""Reusable version selector and QC editor for any scene."""

import streamlit as st

from render_service import probe
from video_version_manager import (
    CHECKS,
    save_selection,
    save_version_qc,
    selected,
    version_qc,
    versions,
)


def show_video_versions(project, scene):
    st.subheader("Video Version Manager")
    names = versions(project, scene)
    if not names:
        st.info("No MP4 versions found.")
        return
    current = selected(project, scene)
    saved = st.query_params.get("video_version", "")
    preferred = saved if saved in names else current
    name = st.selectbox(
        "Version to inspect",
        names,
        index=names.index(preferred) if preferred in names else 0,
        key=f"version_{project.name}_{scene}",
    )
    if st.query_params.get("video_version") != name:
        st.query_params["video_version"] = name
    path = project / "scenes" / scene / name
    try:
        media = probe(path)
        st.json(media)
        st.video(path.read_bytes(), format="video/mp4")
    except (OSError, ValueError, RuntimeError) as exc:
        st.error(f"Invalid MP4: {exc}")
        return
    qc = version_qc(project, scene, name)
    with st.form(f"version_qc_{project.name}_{scene}_{name}"):
        checks = {}
        for k in CHECKS:
            old = qc.get("checks", {}).get(k, {})
            prior = (
                old.get("status", "NOT_CHECKED")
                if isinstance(old, dict)
                else "NOT_CHECKED"
            )
            options = [
                "NOT_CHECKED",
                "PASS",
                "PASS_USER_REVIEWED",
                "FAIL",
                "NEEDS_REVIEW",
            ]
            checks[k] = st.selectbox(
                k, options, index=options.index(prior) if prior in options else 0
            )
        overall = st.selectbox(
            "Overall QC",
            ["NOT_REVIEWED", "PASS", "NEEDS_POSTPRODUCTION_REVIEW", "FAIL"],
            index=["NOT_REVIEWED", "PASS", "NEEDS_POSTPRODUCTION_REVIEW", "FAIL"].index(
                qc.get("overall_qc", "NOT_REVIEWED")
            )
            if qc.get("overall_qc")
            in ["NOT_REVIEWED", "PASS", "NEEDS_POSTPRODUCTION_REVIEW", "FAIL"]
            else 0,
        )
        approved = st.checkbox(
            "Approved for merge", value=qc.get("approved_for_merge", False)
        )
        if st.form_submit_button("Save version QC"):
            try:
                save_version_qc(project, scene, name, checks, overall, approved)
                st.success("Version QC saved")
            except (OSError, ValueError) as exc:
                st.error(str(exc))
    if st.button(
        "Use this version in Movie Studio", key=f"select_version_{project.name}_{scene}"
    ):
        if version_qc(project, scene, name).get("overall_qc") != "PASS":
            st.error("QC PASS required before selection")
        else:
            save_selection(project, scene, name)
            st.success("Movie source saved")
