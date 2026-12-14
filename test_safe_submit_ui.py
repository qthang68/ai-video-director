"""Persistent, offline Streamlit Safe Submit demo. No Gemini calls.
Run: py -m streamlit run test_safe_submit_ui.py --server.port 8502
"""

import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path

import streamlit as st

st.set_page_config(page_title="Safe Submit Persistent Mock", layout="centered")
STATE = Path(__file__).resolve().parent / "safe_submit_mock_state.json"
DEFAULT = {
    "phase": "IDLE",
    "mock_requests": 0,
    "completed_scenes": 0,
    "updated_at": None,
}


def read_state():
    if not STATE.exists():
        return dict(DEFAULT)
    try:
        data = json.loads(STATE.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("phase") not in (
            "IDLE",
            "SUBMITTED",
            "RUNNING",
            "COMPLETED",
            "REVIEW_REQUIRED",
        ):
            raise ValueError("Invalid state")
        return data
    except (OSError, ValueError):
        return {
            "phase": "REVIEW_REQUIRED",
            "mock_requests": 0,
            "completed_scenes": 0,
            "error": "Unreadable state file",
        }


def save_state(data):
    data = dict(data, updated_at=datetime.now(UTC).isoformat())
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, STATE)


def submit():
    data = read_state()
    if data["phase"] != "IDLE":
        return
    data["phase"] = "SUBMITTED"
    save_state(data)


def reset():
    if read_state()["phase"] in ("RUNNING", "SUBMITTED"):
        return
    save_state(DEFAULT)


state = read_state()
st.title("Safe Submit | Persistent Mock Test")
st.info("No Gemini API calls. State is stored locally in safe_submit_mock_state.json.")
a, b = st.columns(2)
a.metric("Phase", state["phase"])
b.metric("Mock submissions", state["mock_requests"])

if state["phase"] == "IDLE":
    consent = st.checkbox("This is a mock test")
    phrase = st.text_input("Type MOCK")
    st.button(
        "Start Mock Batch",
        type="primary",
        disabled=not (consent and phrase == "MOCK"),
        on_click=submit,
    )
elif state["phase"] == "SUBMITTED":
    state["phase"] = "RUNNING"
    state["mock_requests"] += 1
    save_state(state)
    with st.status("RUNNING | Mock processing", expanded=True) as box:
        bar = st.progress(0)
        for i in range(3):
            time.sleep(1)
            bar.progress((i + 1) / 3)
            st.write(f"scene_{i + 3:03d}: simulated complete")
        state["phase"] = "COMPLETED"
        state["completed_scenes"] = 3
        save_state(state)
        box.update(label="COMPLETED", state="complete")
    st.success("One mock submission completed. No API requests were made.")
elif state["phase"] == "RUNNING":
    st.error(
        "REVIEW REQUIRED: A previous mock run was interrupted. No automatic retry."
    )
elif state["phase"] == "COMPLETED":
    st.success("COMPLETED | State survives browser refresh and server restart")
    st.metric("Completed scenes", state["completed_scenes"])
    st.button("Reset mock test", on_click=reset)
else:
    st.error("REVIEW REQUIRED: Inspect local state before resetting.")
    st.button("Reset after review", on_click=reset)

st.caption(
    "Shared local test state across tabs. Not a production multi-user transaction store."
)
