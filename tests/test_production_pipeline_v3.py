"""Production pipeline regression: offline, temporary data only."""

import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

# ======================================
# PROJECT ROOT IMPORT FIX
# ======================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from final_movie_qc_v2 import inspect_srt
from merge_preflight_v2 import check
from publish_guard import assess
from video_version_manager import CHECKS


@pytest.fixture
def project(tmp_path):
    p = tmp_path / "offline_project"
    (p / "output").mkdir(parents=True)
    return p


def test_subtitle_valid(project):
    s = project / "output" / "ok.srt"
    s.write_text(
        "1\n00:00:01,000 --> 00:00:03,000\nHello\n\n2\n00:00:04,000 --> 00:00:05,000\nWorld\n",
        encoding="utf-8",
    )
    assert inspect_srt(s, 10)["entries"] == 2


@pytest.mark.parametrize(
    "timing", [("00:00:02,000", "00:00:01,000"), ("00:00:01,000", "00:00:12,000")]
)
def test_subtitle_invalid(project, timing):
    s = project / "output" / "bad.srt"
    s.write_text(f"1\n{timing[0]} --> {timing[1]}\nBad\n", encoding="utf-8")
    with pytest.raises(ValueError):
        inspect_srt(s, 10)


def test_merge_rejects_unapproved_repaired(project):
    scene = "scene_001"
    path = project / "scenes" / scene / "video_repaired.mp4"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"fake")
    (project / "output" / "movie_scene_overrides.json").write_text(
        json.dumps({scene: path.name})
    )
    media = [(1, scene, path, {"duration": 10})]
    with patch("merge_preflight_v2.validate", return_value=(media, None, {}, [])):
        result = check(project, expected=1)
    assert not result["ready"]


def test_merge_accepts_approved_repaired(project):
    scene = "scene_001"
    path = project / "scenes" / scene / "video_repaired.mp4"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"fake")
    (project / "output" / "movie_scene_overrides.json").write_text(
        json.dumps({scene: path.name})
    )
    checks = {k: {"status": "PASS"} for k in CHECKS}
    (path.parent / "qc_checklist.json").write_text(
        json.dumps(
            {
                "video_versions": {
                    path.name: {
                        "checks": checks,
                        "overall_qc": "PASS",
                        "approved_for_merge": True,
                    }
                }
            }
        )
    )
    with patch(
        "merge_preflight_v2.validate",
        return_value=([(1, scene, path, {"duration": 10})], None, {}, []),
    ):
        result = check(project, expected=1)
    assert result["ready"] and result["sources"][0]["source"] == str(path)


def test_publish_missing_approval_blocked(project):
    assert assess(project)["final_status"] == "NOT_READY"


def test_publish_hash_mismatch_blocked(project):
    out = project / "output"
    movie = out / "movie_complete.mp4"
    movie.write_bytes(b"A" * 2048)
    (out / "final_movie_approval.json").write_text(
        json.dumps(
            {
                "project": project.name,
                "human_review": "APPROVED",
                "video_sha256": "wrong",
            }
        )
    )
    result = assess(project)
    assert result["final_status"] == "NOT_READY"
    assert result["checks"]["video_integrity"] == "FAIL"
