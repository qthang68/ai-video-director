"""
AI Video Director v3.0
Regression Test Suite - Phase 0

All tests use temporary project data.
No Gemini API calls.
No real project files are modified.
"""

import sys
from pathlib import Path

import pytest

# Allow importing modules from project root
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from persistent_batch_lock import (
    acquire,
    read_lock,
    release,
)
from video_version_manager import (
    CHECKS,
    save_selection,
    save_version_qc,
    selected,
    version_qc,
    versions,
)

# ======================================
# TEST PROJECT FIXTURE
# ======================================


@pytest.fixture
def project(tmp_path):

    p = tmp_path / "test_project"

    scene_dir = p / "scenes" / "scene_001"
    scene_dir.mkdir(parents=True)

    (scene_dir / "video.mp4").write_bytes(b"original")

    (scene_dir / "video_repaired.mp4").write_bytes(b"repaired")

    return p


# ======================================
# REG-001
# VIDEO VERSION DISCOVERY
# ======================================


def test_video_versions_discovery(project):

    result = versions(project, "scene_001")

    assert result == [
        "video.mp4",
        "video_repaired.mp4",
    ]


# ======================================
# REG-002
# PERSISTENT VIDEO SELECTION
# ======================================


def test_default_and_persistent_selection(project):

    assert selected(project, "scene_001") == "video.mp4"

    save_selection(project, "scene_001", "video_repaired.mp4")

    assert selected(project, "scene_001") == "video_repaired.mp4"

    save_selection(project, "scene_001", "video.mp4")

    assert selected(project, "scene_001") == "video.mp4"


# ======================================
# REG-003
# REJECT INVALID VIDEO VERSION
# ======================================


def test_reject_missing_version(project):

    with pytest.raises(ValueError):
        save_selection(project, "scene_001", "../other.mp4")


# ======================================
# REG-004
# VERSION-SPECIFIC QC ISOLATION
# ======================================


def test_qc_isolation_and_reload(project):

    checks = {key: "PASS" for key in CHECKS}

    save_version_qc(project, "scene_001", "video_repaired.mp4", checks, "PASS", True)

    repaired_qc = version_qc(project, "scene_001", "video_repaired.mp4")

    assert repaired_qc["approved_for_merge"] is True

    original_qc = version_qc(project, "scene_001", "video.mp4")

    assert original_qc["overall_qc"] == "NOT_REVIEWED"


# ======================================
# REG-005
# REJECT INCOMPLETE QC APPROVAL
# ======================================


def test_qc_rejects_incomplete_approval(project):

    checks = {key: "PASS" for key in CHECKS}

    checks["narration"] = "NOT_CHECKED"

    with pytest.raises(ValueError):
        save_version_qc(
            project, "scene_001", "video_repaired.mp4", checks, "PASS", True
        )


# ======================================
# REG-006
# PERSISTENT BATCH LOCK SAFETY
# ======================================


def test_batch_lock_exclusive_and_owner(project):

    token = acquire(project, ["scene_001"])

    assert read_lock(project)["status"] == "RUNNING"

    # Duplicate batch must be blocked
    with pytest.raises(FileExistsError):
        acquire(project, ["scene_001"])

    # Wrong owner cannot release lock
    with pytest.raises(RuntimeError):
        release(project, "wrong-token")

    # Correct owner releases lock
    release(project, token)

    assert read_lock(project) is None


# ======================================
# REG-007
# CORRUPTED LOCK FAILS CLOSED
# ======================================


def test_corrupt_lock_fails_closed(project):

    lock = project / "jobs" / ".batch_render.lock"

    lock.parent.mkdir(parents=True, exist_ok=True)

    lock.write_text("{invalid", encoding="utf-8")

    result = read_lock(project)

    assert result["status"] == "UNKNOWN"
