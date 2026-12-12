"""Human review approval for the latest final_movie_qc report.

Run: py final_qc_approval.py
This never modifies the video and never auto-approves it.
"""

# 1. Chức năng
# ✅ Đọc báo cáo Final Movie QC mới nhất
# ✅ Chỉ cho phép phê duyệt khi không có lỗi kỹ thuật
# ✅ Hỏi xác nhận hình ảnh, âm thanh và phụ đề
# ✅ Ghi tên người duyệt và thời gian duyệt
# ✅ Tạo mã SHA-256 để nhận diện phiên bản video
# ✅ Lưu trạng thái READY_FOR_PUBLISH
# 2. Cách chạy
# py final_qc_approval.py

import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECTS = ROOT / "projects"


def file_sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_json(path, value):
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(
            json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def select_project():
    if not PROJECTS.is_dir():
        raise RuntimeError("Projects directory not found")
    projects = sorted(
        (p for p in PROJECTS.iterdir() if p.is_dir()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if not projects:
        raise RuntimeError("No projects found")
    print("\nAVAILABLE PROJECTS")
    for number, project in enumerate(projects, 1):
        print(f"{number}. {project.name}")
    while True:
        answer = input("Select project (Enter=newest, Q=quit): ").strip()
        if answer.lower() == "q":
            return None
        if not answer:
            return projects[0]
        if answer.isdigit() and 1 <= int(answer) <= len(projects):
            return projects[int(answer) - 1]
        match = next((p for p in projects if p.name == answer), None)
        if match:
            return match
        print("Invalid selection.")


def latest_report(output):
    reports = sorted(
        output.glob("final_movie_qc_*.json"),
        key=lambda p: (p.stat().st_mtime_ns, p.name),
        reverse=True,
    )
    if not reports:
        raise RuntimeError(
            "No final_movie_qc report found. Run final_movie_qc.py first."
        )
    return reports[0]


def approve(project):
    output = project / "output"
    movie = output / "movie_complete.mp4"
    if not movie.is_file() or movie.stat().st_size < 1024:
        raise RuntimeError("Missing or invalid movie_complete.mp4")
    report_path = latest_report(output)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if not isinstance(report, dict) or report.get("project") != project.name:
        raise RuntimeError("QC report project mismatch")
    if report.get("error_count") != 0 or report.get("technical_pass") is not True:
        raise RuntimeError("Technical QC must pass with zero errors before approval")
    if report.get("health") not in ("PASS", "WARNING"):
        raise RuntimeError("QC health is not acceptable for review")
    if report.get("final_video"):
        # Compare only filename to support reports made on different Windows machines.
        reported_name = str(report["final_video"]).replace("\\", "/").split("/")[-1]
        if reported_name != movie.name:
            raise RuntimeError("QC report references another video")
    if movie.stat().st_mtime_ns > report_path.stat().st_mtime_ns:
        raise RuntimeError("Video was modified after QC. Run final_movie_qc.py again.")

    print("\nHUMAN REVIEW")
    print("Project:", project.name)
    print("Video:", movie)
    print("QC:", report_path.name)
    print("Technical QC:", report["health"])
    print("Warnings:", report.get("warning_count", 0))
    print("\nReview checklist:")
    print("1. Visual quality and scene order")
    print("2. Audible speech and music balance")
    print("3. Subtitle wording, timing, and readability")
    print("4. Beginning, middle, and ending of the video")
    for question in (
        "Visual quality and scene order approved? (y/N): ",
        "Audio and speech approved? (y/N): ",
        "Subtitle accuracy and timing approved? (y/N): ",
        "Entire video reviewed and approved? (y/N): ",
    ):
        if input(question).strip().lower() != "y":
            print("Approval not granted. Existing reports unchanged.")
            return 1
    reviewer = input("Reviewer name (required): ").strip()
    if not reviewer:
        print("Reviewer name required. Approval not granted.")
        return 1
    if input("Type APPROVE to publish approval: ").strip() != "APPROVE":
        print("Cancelled. Approval not granted.")
        return 1

    # Recheck file state after interactive prompts; hash protects against later changes.
    if movie.stat().st_mtime_ns > report_path.stat().st_mtime_ns:
        raise RuntimeError("Video changed during review. Run QC again.")
    checksum = file_sha256(movie)
    now = datetime.now(UTC).isoformat(timespec="seconds")
    approval = {
        "project": project.name,
        "human_review": "APPROVED",
        "reviewer": reviewer,
        "approved_at": now,
        "video_file": str(movie),
        "video_sha256": checksum,
        "qc_report": report_path.name,
        "technical_qc": report["health"],
        "technical_errors": 0,
        "review_items": ["visuals", "audio", "subtitles", "full_video"],
        "final_status": "READY_FOR_PUBLISH",
        "note": "Approval is valid only while video SHA256 matches.",
    }
    approval_path = output / "final_movie_approval.json"
    atomic_json(approval_path, approval)
    print("\nHUMAN REVIEW APPROVED")
    print("Final status: READY_FOR_PUBLISH")
    print("Approval saved:", approval_path)
    print("SHA256:", checksum)
    return 0


def main():
    project = select_project()
    if project is None:
        return 0
    return approve(project)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ValueError, json.JSONDecodeError) as exc:
        print("APPROVAL FAILED:", exc)
        sys.exit(1)
    except (KeyboardInterrupt, EOFError):
        print("\nCancelled.")
        sys.exit(130)
