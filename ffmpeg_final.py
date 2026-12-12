"""Burn movie.srt into final_video.mp4 using FFmpeg (Windows-friendly)."""
# 1. Chức năng
# ✅ Chọn project
# ✅ Kiểm tra final_video.mp4 bằng FFprobe
# ✅ Kiểm tra movie.srt
# ✅ Xác nhận ready_for_final_merge
# ✅ Chèn phụ đề bằng FFmpeg và libass
# ✅ Giữ nguyên âm thanh gốc
# ✅ Xuất H.264, MP4
# ✅ Không ghi đè video cũ khi chưa xác nhận
# ✅ Tạo final_render_report_*.json
# Phiên bản mới sẽ:
# ✅ Ưu tiên movie_aligned.srt từ Whisper
# ✅ Cho phép chọn phụ đề gốc hoặc phụ đề đã căn chỉnh
# ✅ Kiểm tra alignment_report.json
# ✅ Kiểm tra timestamp phụ đề
# ✅ Giữ nguyên âm thanh Gemini Omni
# ✅ Chèn phụ đề bằng FFmpeg
# ✅ Xuất movie_complete.mp4
# ✅ Tạo báo cáo ghi nhận nguồn phụ đề đã sử dụng

# 2. Cách chạy
# py ffmpeg_final.py

"""Burn original or Whisper-aligned SRT into final_video.mp4 with FFmpeg."""
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECTS = ROOT / "projects"
END_TOLERANCE = 1.0


def select_project():
    if not PROJECTS.is_dir():
        raise RuntimeError("Missing projects directory")
    projects = sorted(
        (p for p in PROJECTS.iterdir() if p.is_dir()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if not projects:
        raise RuntimeError("No projects found")
    print("\nAVAILABLE PROJECTS")
    for i, p in enumerate(projects, 1):
        print(f"{i}. {p.name}")
    while True:
        answer = input("Select project (Enter=newest, Q=quit): ").strip()
        if answer.lower() == "q":
            return None
        if not answer:
            return projects[0]
        if answer.isdigit() and 1 <= int(answer) <= len(projects):
            return projects[int(answer) - 1]
        found = next((p for p in projects if p.name == answer), None)
        if found:
            return found
        print("Invalid selection.")


def probe(path):
    if not path.is_file() or path.stat().st_size < 1024:
        raise ValueError(f"Missing, empty or invalid video: {path}")
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=codec_type,codec_name,width,height",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=45,
        check=False,
    )
    if result.returncode:
        raise RuntimeError("FFprobe failed: " + result.stderr[-400:])
    data = json.loads(result.stdout)
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video is None:
        raise ValueError("No video stream")
    duration = float(data.get("format", {}).get("duration") or 0)
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Invalid video duration")
    return {
        "duration_seconds": round(duration, 3),
        "video_codec": video.get("codec_name"),
        "width": video.get("width"),
        "height": video.get("height"),
        "has_audio": any(s.get("codec_type") == "audio" for s in streams),
    }


def srt_seconds(value):
    m = re.fullmatch(r"(\d+):(\d{2}):(\d{2}),(\d{3})", value.strip())
    if not m:
        raise ValueError(f"Invalid SRT timestamp: {value}")
    h, minute, second, ms = map(int, m.groups())
    if minute >= 60 or second >= 60:
        raise ValueError(f"Invalid SRT timestamp: {value}")
    return 3600 * h + 60 * minute + second + ms / 1000


def validate_srt(path, video_duration):
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError(f"Subtitle missing or empty: {path}")
    content = path.read_text(encoding="utf-8-sig")
    matches = re.findall(
        r"(?m)^\s*(\d{2}:\d{2}:\d{2},\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2},\d{3})\s*$",
        content,
    )
    if not matches:
        raise ValueError("No SRT timestamp ranges found")
    previous_end = 0.0
    for begin, finish in matches:
        start, end = srt_seconds(begin), srt_seconds(finish)
        if end <= start or start < previous_end - 0.001:
            raise ValueError("Invalid or overlapping subtitle intervals")
        previous_end = end
    if previous_end > video_duration + END_TOLERANCE:
        raise ValueError(
            f"Subtitles end at {previous_end:.3f}s; video ends at {video_duration:.3f}s"
        )
    return {"entries": len(matches), "last_end_seconds": round(previous_end, 3)}


def choose_subtitle(project, duration):
    output = project / "output"
    aligned = output / "movie_aligned.srt"
    original = output / "movie.srt"
    print("\nSELECT SUBTITLE SOURCE")
    print("1. movie_aligned.srt (Whisper speech timing)")
    print("2. movie.srt (original narration timing)")
    print("Q. Cancel")
    default = "1" if aligned.is_file() else "2"
    while True:
        choice = (
            input(f"Select subtitle (Enter={default}): ").strip().lower() or default
        )
        if choice == "q":
            return None, None, None
        if choice not in ("1", "2"):
            print("Invalid selection.")
            continue
        source = aligned if choice == "1" else original
        details = validate_srt(source, duration)
        report_path = None
        if choice == "1":
            report_path = output / "alignment_report.json"
            if not report_path.is_file():
                raise ValueError(
                    "Missing alignment_report.json. Run align_subtitles.py"
                )
            report = json.loads(report_path.read_text(encoding="utf-8"))
            if (
                not isinstance(report, dict)
                or report.get("project") != project.name
                or report.get("ready") is not True
                or report.get("speech_detected") is not True
            ):
                raise ValueError(
                    "Whisper alignment report is not ready or belongs to another project"
                )
            if report.get("speech_segments") != details["entries"]:
                raise ValueError(
                    "Aligned SRT segment count differs from alignment report"
                )
            if report.get("source_duration_seconds") is not None:
                if (
                    abs(float(report["source_duration_seconds"]) - duration)
                    > END_TOLERANCE
                ):
                    raise ValueError(
                        "Alignment report was generated for a different video duration"
                    )
            print(
                "Note: Whisper recognition should be reviewed for transcription mistakes."
            )
        else:
            reports = sorted(
                output.glob("subtitle_report_*.json"),
                key=lambda p: p.stat().st_mtime_ns,
                reverse=True,
            )
            if not reports:
                raise ValueError("Missing subtitle report. Run subtitles.py")
            report_path = reports[0]
            report = json.loads(report_path.read_text(encoding="utf-8"))
            if (
                not isinstance(report, dict)
                or report.get("project") != project.name
                or report.get("ready_for_final_merge") is not True
            ):
                raise ValueError(
                    "Original subtitle report is not ready_for_final_merge"
                )
        return source, details, report_path


def main():
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise RuntimeError("FFmpeg and FFprobe are required on PATH")
    project = select_project()
    if project is None:
        return 0
    output = project / "output"
    input_video = output / "final_video.mp4"
    destination = output / "movie_complete.mp4"
    input_info = probe(input_video)
    source, subtitle_info, report_path = choose_subtitle(
        project, input_info["duration_seconds"]
    )
    if source is None:
        print("Cancelled.")
        return 0
    print("\nFINAL MOVIE VALIDATION PASSED")
    print("Video:", input_video)
    print("Subtitle:", source)
    print("Subtitle entries:", subtitle_info["entries"])
    print("Duration:", input_info["duration_seconds"])
    print("Output:", destination)
    if destination.exists():
        if (
            input("Replace existing movie_complete.mp4? Type REPLACE: ").strip()
            != "REPLACE"
        ):
            print("Cancelled. Existing file unchanged.")
            return 0
    elif input("Burn subtitles into movie? Type YES: ").strip() != "YES":
        print("Cancelled.")
        return 0
    with tempfile.TemporaryDirectory(prefix="subtitle_burn_") as directory:
        work = Path(directory)
        (work / "subtitles.srt").write_text(
            source.read_text(encoding="utf-8-sig"), encoding="utf-8"
        )
        intermediate = work / "movie_complete.mp4"
        # Relative path avoids drive-letter escaping in FFmpeg filter on Windows.
        subtitle_filter = (
            "subtitles=subtitles.srt:"
            "force_style='FontName=Arial,FontSize=18,Outline=2,Shadow=1,Alignment=2,MarginV=35'"
        )
        command = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(input_video),
            "-map",
            "0:v:0",
            "-map",
            "0:a?",
            "-vf",
            subtitle_filter,
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "copy",
            "-movflags",
            "+faststart",
            str(intermediate),
        ]
        print("\nBurning subtitles...")
        result = subprocess.run(
            command, cwd=work, capture_output=True, text=True, check=False
        )
        if result.returncode:
            raise RuntimeError("FFmpeg failed: " + result.stderr[-1500:])
        result_info = probe(intermediate)
        if (
            abs(result_info["duration_seconds"] - input_info["duration_seconds"])
            > END_TOLERANCE
        ):
            raise RuntimeError("Output duration differs unexpectedly from input")
        staged = output / "movie_complete.pending.mp4"
        if staged.exists():
            raise RuntimeError(f"Staging file already exists: {staged}")
        try:
            shutil.copy2(intermediate, staged)
            probe(staged)
            os.replace(staged, destination)
        finally:
            staged.unlink(missing_ok=True)
    report = {
        "project": project.name,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "input_video": str(input_video),
        "subtitle_source": "whisper_aligned"
        if source.name == "movie_aligned.srt"
        else "original",
        "subtitle_file": str(source),
        "subtitle_report": str(report_path),
        "subtitle_entries": subtitle_info["entries"],
        "output_video": str(destination),
        "input_duration_seconds": input_info["duration_seconds"],
        "output_duration_seconds": result_info["duration_seconds"],
        "video_codec": result_info["video_codec"],
        "has_audio": result_info["has_audio"],
        "success": True,
    }
    report_path = (
        output / f"final_render_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    )
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("\nFINAL MOVIE CREATED")
    print("Video:", destination)
    print("Subtitle source:", source.name)
    print("Report:", report_path)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (
        OSError,
        ValueError,
        RuntimeError,
        json.JSONDecodeError,
        subprocess.TimeoutExpired,
    ) as exc:
        print("\nFINAL RENDER ABORTED:", exc)
        sys.exit(1)
    except (KeyboardInterrupt, EOFError):
        print("\nCancelled.")
        sys.exit(130)
