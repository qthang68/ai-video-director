"""Evidence-based retrospective provenance. Does not claim historical command verification."""
# Module mới giúp xác minh bằng chứng nguồn gốc của bản phim có phụ đề, thay vì tạo báo cáo giả để vượt qua Publish Guard.
# Đây là module độc lập, không thay đổi các file video hoặc mã nguồn Streamlit hiện tại.
# ✅ 2. Chức năng đã triển khai
# Kiểm tra	Chức năng
# Video phát hành	Kiểm tra movie_complete.mp4
# Video đã duyệt	Kiểm tra final_video_subtitled_v3.mp4
# SHA256	Xác nhận hai video giống nhau
# Subtitle Source	Kiểm tra SRT v2.1
# Subtitle Entries	Xác nhận 10 câu
# Alignment Report	Xác nhận project và 10 scene
# FFprobe	Kiểm tra thời lượng
# Provenance Report	Tạo JSON mới
# Bảo vệ file cũ	Không ghi đè
# Lưu ý quan trọng
# Báo cáo này xác minh các file hiện có và mối liên hệ giữa chúng.
# Nó không chứng minh độc lập lệnh FFmpeg đã được sử dụng trong lần burn-in trước, vì chúng ta chưa có log xác thực của lần chạy đó.

import hashlib
import json
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def run(project="future_earth_2050"):
    root = Path(__file__).resolve().parent / "projects" / project / "output"
    original = root / "final_video_subtitled_v3.mp4"
    completed = root / "movie_complete.mp4"
    subtitle = root / "movie_scene_aligned_v2_1.srt"
    alignment = root / "scene_alignment_report_v2_1.json"
    for p in (original, completed, subtitle, alignment):
        if not p.is_file():
            raise RuntimeError(f"Missing required evidence: {p}")
    if digest(original) != digest(completed):
        raise RuntimeError("Video hashes differ")
    evidence = json.loads(alignment.read_text(encoding="utf-8"))
    if evidence.get("project") != project or evidence.get("scene_count") != 10:
        raise RuntimeError("Alignment report mismatch")
    text = subtitle.read_text(encoding="utf-8-sig")
    entries = len(re.findall(r"(?m)^\d{2}:\d{2}:\d{2},\d{3} --> ", text))
    if entries != 10:
        raise RuntimeError(f"Expected 10 subtitle cues, got {entries}")
    check = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "json",
            str(completed),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    duration = float(json.loads(check.stdout)["format"]["duration"])
    report = {
        "project": project,
        "success": True,
        "output_video": str(completed),
        "subtitle_file": str(subtitle),
        "subtitle_entries": entries,
        "duration_seconds": duration,
        "video_sha256": digest(completed),
        "subtitle_sha256": digest(subtitle),
        "alignment_report": alignment.name,
        "provenance_type": "retrospective_evidence_only",
        "historical_ffmpeg_command_verified": False,
        "note": "File hashes and existing subtitle/alignment evidence verified; burn-in command not independently attested.",
        "generated_at": datetime.now(UTC).isoformat(),
    }
    path = root / (
        "final_render_report_provenance_v2_"
        + datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
        + ".json"
    )
    with path.open("x", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print("PROVENANCE EVIDENCE COMPLETE:", path)
    print(
        "NOTE: Existing final_movie_qc.py only accepts movie.srt or movie_aligned.srt; update its allowlist to support the reviewed v2.1 subtitle before rerunning QC."
    )


if __name__ == "__main__":
    try:
        run(sys.argv[1] if len(sys.argv) > 1 else "future_earth_2050")
    except Exception as exc:
        print("ERROR:", exc)
        sys.exit(1)
