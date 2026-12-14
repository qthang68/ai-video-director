"""Publish gate: video SHA256, QC freshness, and append-only publish history.

Usage: py publish_guard.py
Requires existing final_movie_qc_*.json and final_movie_approval.json.
Does not upload to a publishing platform.
"""

# Script tích hợp ba chức năng:
# 1. Video Integrity
# Kiểm tra:
# movie_complete.mp4 tồn tại.
# SHA-256 của video hiện tại khớp với final_movie_approval.json.
# Nếu video thay đổi, trạng thái chuyển thành NOT_READY.
# 2. QC Freshness
# Kiểm tra:
# Final Movie QC đã đạt yêu cầu.
# Báo cáo QC không cũ hơn video.
# Human Review tham chiếu đúng báo cáo QC mới nhất.
# Lưu ý: Để xác minh chặt chẽ phiên bản video đã qua QC, nên bổ sung video_sha256 vào final_movie_qc.py. Phiên bản hiện tại sử dụng thêm thời gian sửa file để kiểm tra độ mới của QC.
# 3. Publish History
# Khi video đạt READY_FOR_PUBLISH, chương trình cho phép ghi nhận lần xuất bản.
# Dữ liệu lưu tại:
# output/publish_history.json
# Bao gồm:
# Thời điểm ghi nhận.
# Người thực hiện.
# Nền tảng xuất bản.
# URL hoặc ID video đã đăng.
# SHA-256 của video.
# Báo cáo QC tương ứng.
# Script không tự đăng video lên YouTube.

import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECTS = ROOT / "projects"


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def latest(output, pattern):
    files = sorted(
        output.glob(pattern), key=lambda p: (p.stat().st_mtime_ns, p.name), reverse=True
    )
    return files[0] if files else None


def load(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Invalid JSON object: {path}")
    return data


def assess(project):
    output = project / "output"
    movie = output / "movie_complete.mp4"
    qc_file = latest(output, "final_movie_qc_*.json")
    approval_file = output / "final_movie_approval.json"
    errors = []
    checks = {"video_integrity": "FAIL", "qc_freshness": "FAIL", "human_review": "FAIL"}
    digest = None
    if not movie.is_file() or movie.stat().st_size < 1024:
        errors.append("movie_complete.mp4 missing or empty")
    else:
        digest = sha256(movie)
    approval = None
    if not approval_file.is_file():
        errors.append("Human review approval missing")
    else:
        try:
            approval = load(approval_file)
            if (
                approval.get("project") != project.name
                or approval.get("human_review") != "APPROVED"
            ):
                errors.append("Human review is not approved for this project")
            elif digest and approval.get("video_sha256") == digest:
                checks["video_integrity"] = "PASS"
                checks["human_review"] = "PASS"
            else:
                errors.append("Approved SHA256 does not match current movie")
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            errors.append(f"Invalid approval: {exc}")
    if qc_file is None:
        errors.append("Final Movie QC report missing")
    else:
        try:
            qc = load(qc_file)
            if (
                qc.get("project") != project.name
                or qc.get("technical_pass") is not True
                or qc.get("error_count") != 0
            ):
                errors.append("Final Movie QC has not passed")
            elif digest and movie.stat().st_mtime_ns <= qc_file.stat().st_mtime_ns:
                recorded_hash = qc.get("video_sha256")
                if recorded_hash and recorded_hash != digest:
                    errors.append("QC report video hash does not match")
                elif approval and approval.get("qc_report") != qc_file.name:
                    errors.append(
                        "Approval references a different QC report; reapprove after latest QC"
                    )
                else:
                    checks["qc_freshness"] = "PASS"
            else:
                errors.append("QC report is older than the current video")
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            errors.append(f"Invalid final QC report: {exc}")
    return {
        "project": project.name,
        "final_status": "READY_FOR_PUBLISH" if not errors else "NOT_READY",
        "video_sha256": digest,
        "qc_report": qc_file.name if qc_file else None,
        "checks": checks,
        "errors": errors,
    }


def choose_project():
    projects = (
        sorted(
            (p for p in PROJECTS.iterdir() if p.is_dir()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if PROJECTS.is_dir()
        else []
    )
    if not projects:
        raise RuntimeError("No projects found")
    for i, p in enumerate(projects, 1):
        print(f"{i}. {p.name}")
    answer = input("Select project (Enter=newest, Q=quit): ").strip()
    if answer.lower() == "q":
        return None
    if not answer:
        return projects[0]
    if answer.isdigit() and 1 <= int(answer) <= len(projects):
        return projects[int(answer) - 1]
    return next((p for p in projects if p.name == answer), None)


def append_history(project, readiness, reviewer, platform, reference):
    history_file = project / "output" / "publish_history.json"
    history = (
        json.loads(history_file.read_text(encoding="utf-8"))
        if history_file.exists()
        else []
    )
    if not isinstance(history, list):
        raise ValueError("publish_history.json must contain a list")
    history.append(
        {
            "recorded_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "project": project.name,
            "video_sha256": readiness["video_sha256"],
            "qc_report": readiness["qc_report"],
            "recorded_by": reviewer,
            "platform": platform,
            "publication_reference": reference,
            "event": "PUBLISH_RECORDED",
        }
    )
    temp = history_file.with_name("publish_history.json.tmp")
    try:
        temp.write_text(
            json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        os.replace(temp, history_file)
    finally:
        temp.unlink(missing_ok=True)
    return history_file


def main():
    project = choose_project()
    if project is None:
        return 0
    result = assess(project)
    print("\nPUBLISH READINESS:", result["final_status"])
    for name, status in result["checks"].items():
        print(f"{name}: {status}")
    for error in result["errors"]:
        print("BLOCKER:", error)
    if result["final_status"] != "READY_FOR_PUBLISH":
        return 1
    print("\nThis tool only records publication; it does not upload video.")
    if input("Record a publication event? (y/N): ").strip().lower() != "y":
        return 0
    reviewer = input("Recorded by: ").strip()
    platform = input("Platform (e.g. YouTube): ").strip()
    reference = input("Published URL or platform ID: ").strip()
    if not reviewer or not platform or not reference:
        print("All fields are required. Nothing recorded.")
        return 1
    if input("Type RECORD to save publish history: ").strip() != "RECORD":
        return 0
    # Revalidate immediately before recording.
    updated = assess(project)
    if (
        updated["final_status"] != "READY_FOR_PUBLISH"
        or updated["video_sha256"] != result["video_sha256"]
    ):
        raise RuntimeError("Publish readiness changed; event not recorded")
    print("Saved:", append_history(project, updated, reviewer, platform, reference))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, ValueError, json.JSONDecodeError) as exc:
        print("ERROR:", exc)
        raise SystemExit(1) from exc
