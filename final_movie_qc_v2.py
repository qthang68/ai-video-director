"""Final technical QC for a completed AI video project.

Requires ffmpeg and ffprobe on PATH. Run: py final_movie_qc.py
Checks metadata, subtitle timing, provenance, and full media decode.
Does not verify the visual appearance or semantic accuracy of burned subtitles.
"""

# ✅ Các cải tiến
# Đọc final_render_report_provenance_v2_*.json.
# Hỗ trợ movie_scene_aligned_v2_1.srt.
# Xác minh SHA256 của video phát hành.
# Xác minh SHA256 của phụ đề.
# Kiểm tra báo cáo Alignment của 10 scene.
# Giữ kiểm tra codec, thời lượng và giải mã FFmpeg.
# Ghi nhận provenance là retrospective_evidence_only.
# Không tự động phê duyệt phát hành.

import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECTS = ROOT / "projects"
DURATION_TOLERANCE = 1.0
EXPECTED_WIDTH = 1280
EXPECTED_HEIGHT = 720


def choose_project():
    if not PROJECTS.is_dir():
        raise RuntimeError("Projects directory not found")
    items = sorted(
        (p for p in PROJECTS.iterdir() if p.is_dir()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if not items:
        raise RuntimeError("No projects found")
    print("\nAVAILABLE PROJECTS")
    for i, p in enumerate(items, 1):
        print(f"{i}. {p.name}")
    while True:
        value = input("Select project (Enter=newest, Q=quit): ").strip()
        if value.lower() == "q":
            return None
        if not value:
            return items[0]
        if value.isdigit() and 1 <= int(value) <= len(items):
            return items[int(value) - 1]
        match = next((p for p in items if p.name == value), None)
        if match:
            return match
        print("Invalid selection.")


def probe(path):
    if not path.is_file() or path.stat().st_size < 1024:
        raise ValueError(f"Missing or too-small video: {path}")
    command = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration,size:stream=codec_type,codec_name,width,height",
        "-of",
        "json",
        str(path),
    ]
    result = subprocess.run(command, capture_output=True, text=True, timeout=60)
    if result.returncode:
        raise RuntimeError(f"FFprobe failed: {result.stderr[-400:]}")
    info = json.loads(result.stdout)
    streams = info.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not video:
        raise ValueError("No video stream")
    duration = float(info.get("format", {}).get("duration") or 0)
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Invalid video duration")
    return {
        "duration_seconds": round(duration, 3),
        "size_bytes": path.stat().st_size,
        "video_codec": video.get("codec_name"),
        "width": video.get("width"),
        "height": video.get("height"),
        "audio_codec": audio.get("codec_name") if audio else None,
        "has_audio": bool(audio),
    }


def read_json(path):
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object: {path.name}")
    return value


def newest_report(output):
    reports = sorted(
        list(output.glob("final_render_report_*.json"))
        + list(output.glob("final_render_report_provenance_v2_*.json")),
        key=lambda p: (p.stat().st_mtime_ns, p.name),
        reverse=True,
    )
    return reports[0] if reports else None


def srt_seconds(value):
    match = re.fullmatch(r"(\d+):(\d{2}):(\d{2}),(\d{3})", value.strip())
    if not match:
        raise ValueError(f"Invalid SRT time: {value}")
    h, m, s, ms = map(int, match.groups())
    if m >= 60 or s >= 60:
        raise ValueError(f"Invalid SRT time: {value}")
    return h * 3600 + m * 60 + s + ms / 1000


def inspect_srt(path, video_duration):
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError(f"Missing or empty SRT: {path}")
    content = path.read_text(encoding="utf-8-sig")
    ranges = re.findall(
        r"(?m)^\s*(\d{2}:\d{2}:\d{2},\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2},\d{3})\s*$",
        content,
    )
    if not ranges:
        raise ValueError("No valid SRT timestamps")
    previous_end = 0.0
    for begin, finish in ranges:
        start, end = srt_seconds(begin), srt_seconds(finish)
        if start < previous_end - 0.001 or end <= start:
            raise ValueError("Overlapping or invalid SRT timestamps")
        previous_end = end
    if previous_end > video_duration + DURATION_TOLERANCE:
        raise ValueError("Subtitle end exceeds movie duration")
    return {"entries": len(ranges), "last_end_seconds": round(previous_end, 3)}


def decode_check(path):
    # Decode the entire file, not just its header. No output is written.
    result = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-v",
            "error",
            "-xerror",
            "-i",
            str(path),
            "-map",
            "0:v:0",
            "-map",
            "0:a?",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    return {
        "passed": result.returncode == 0,
        "error": result.stderr[-1200:] if result.returncode else None,
    }


def run():
    if not shutil.which("ffprobe") or not shutil.which("ffmpeg"):
        raise RuntimeError("ffprobe and ffmpeg must be available on PATH")
    project = choose_project()
    if project is None:
        return 0
    output = project / "output"
    completed = output / "movie_complete.mp4"
    merged = output / "final_video.mp4"
    errors, warnings, checks = [], [], {}
    final_info = None
    merged_info = None
    subtitle_source = None
    render_report = None
    report_file = newest_report(output)

    for label, path in [("complete_video", completed), ("merged_video", merged)]:
        try:
            checks[label] = probe(path)
        except (
            OSError,
            ValueError,
            RuntimeError,
            json.JSONDecodeError,
            subprocess.TimeoutExpired,
        ) as exc:
            errors.append(f"{label}: {exc}")

    final_info = checks.get("complete_video")
    merged_info = checks.get("merged_video")
    if final_info:
        if final_info["video_codec"] != "h264":
            warnings.append("Final video codec is not H.264")
        if (final_info["width"], final_info["height"]) != (
            EXPECTED_WIDTH,
            EXPECTED_HEIGHT,
        ):
            warnings.append("Final video resolution is not 1280x720")
        if not final_info["has_audio"]:
            errors.append("Final movie has no audio stream")
        elif final_info["audio_codec"] != "aac":
            warnings.append("Final audio codec is not AAC")
    if final_info and merged_info:
        difference = abs(
            final_info["duration_seconds"] - merged_info["duration_seconds"]
        )
        checks["duration_difference_seconds"] = round(difference, 3)
        if difference > DURATION_TOLERANCE:
            errors.append(f"Final movie differs from merged video by {difference:.3f}s")

    if report_file:
        try:
            render_report = read_json(report_file)
            if render_report.get("project") != project.name:
                errors.append("Final render report project mismatch")
            if render_report.get("success") is not True:
                errors.append("Final render report does not indicate success")
            source_value = render_report.get("subtitle_file")
            if not isinstance(source_value, str) or not source_value:
                errors.append("Final render report lacks subtitle_file")
            else:
                # The report may contain an absolute Windows path from another machine.
                subtitle_source = output / Path(source_value.replace("\\", "/")).name
                if subtitle_source.name not in (
                    "movie_aligned.srt",
                    "movie.srt",
                    "movie_scene_aligned_v2_1.srt",
                ):
                    errors.append("Unexpected subtitle source in final render report")
            if render_report.get("provenance_type") == "retrospective_evidence_only":

                def file_hash(path):
                    h = hashlib.sha256()
                    with path.open("rb") as handle:
                        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                            h.update(chunk)
                    return h.hexdigest()

                if render_report.get("historical_ffmpeg_command_verified") is not False:
                    errors.append(
                        "Retrospective provenance must not claim historical command verification"
                    )
                if render_report.get("video_sha256") != file_hash(completed):
                    errors.append("Provenance video SHA256 mismatch")
                if subtitle_source and subtitle_source.is_file():
                    if render_report.get("subtitle_sha256") != file_hash(
                        subtitle_source
                    ):
                        errors.append("Provenance subtitle SHA256 mismatch")
                else:
                    errors.append("Provenance subtitle file missing")
                alignment = output / "scene_alignment_report_v2_1.json"
                if (
                    render_report.get("alignment_report") != alignment.name
                    or not alignment.is_file()
                ):
                    errors.append("Provenance alignment report missing or mismatched")
                else:
                    aligned = read_json(alignment)
                    if (
                        aligned.get("project") != project.name
                        or aligned.get("scene_count") != 10
                    ):
                        errors.append("Provenance alignment content mismatch")
                checks["provenance_type"] = "retrospective_evidence_only"
                warnings.append(
                    "Historical FFmpeg burn-in command not independently attested"
                )
            reported_output = render_report.get("output_video")
            if (
                reported_output
                and Path(str(reported_output).replace("\\", "/")).name != completed.name
            ):
                errors.append(
                    "Final render report references a different output filename"
                )
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            errors.append(f"Final render report invalid: {exc}")
    else:
        errors.append(
            "Missing final_render_report_*.json; cannot verify subtitle provenance"
        )

    if subtitle_source and final_info:
        try:
            checks["subtitles"] = inspect_srt(
                subtitle_source, final_info["duration_seconds"]
            )
            if (
                render_report
                and render_report.get("subtitle_entries")
                != checks["subtitles"]["entries"]
            ):
                errors.append("Subtitle count differs from final render report")
            if subtitle_source.name == "movie_aligned.srt":
                alignment = read_json(output / "alignment_report.json")
                if (
                    alignment.get("project") != project.name
                    or alignment.get("ready") is not True
                ):
                    errors.append(
                        "Whisper alignment report is not ready or project mismatched"
                    )
                if alignment.get("speech_segments") != checks["subtitles"]["entries"]:
                    errors.append("Whisper segment count differs from SRT")
                warnings.append(
                    "Whisper transcript accuracy and burned subtitle appearance require visual review"
                )
            else:
                warnings.append(
                    "Original narration subtitles may not match native Gemini speech"
                )
            if subtitle_source.stat().st_mtime > completed.stat().st_mtime:
                warnings.append(
                    "Subtitle file changed after movie render; burn subtitles again"
                )
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            errors.append(f"Subtitle validation failed: {exc}")

    if final_info:
        print("\nDecoding complete video with FFmpeg...")
        try:
            checks["decode"] = decode_check(completed)
            if not checks["decode"]["passed"]:
                errors.append(
                    "Full video/audio decode failed: " + str(checks["decode"]["error"])
                )
        except (OSError, subprocess.TimeoutExpired) as exc:
            errors.append(f"Decode check failed: {exc}")

    health = "FAIL" if errors else "WARNING" if warnings else "PASS"
    report = {
        "project": project.name,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "health": health,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "final_video": str(completed),
        "subtitle_source": str(subtitle_source) if subtitle_source else None,
        "render_report": str(report_file) if report_file else None,
        "checks": checks,
        "technical_pass": not errors,
        "human_review_required": True,
    }
    output.mkdir(parents=True, exist_ok=True)
    destination = (
        output / f"final_movie_qc_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    )
    destination.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("\nFINAL MOVIE QC")
    print("Project:", project.name)
    print("Health:", health)
    print("Errors:", len(errors))
    print("Warnings:", len(warnings))
    if final_info:
        print("Duration:", final_info["duration_seconds"], "seconds")
        print(
            "Video:",
            final_info["video_codec"],
            final_info["width"],
            "x",
            final_info["height"],
        )
        print("Audio:", final_info["audio_codec"])
    for issue in errors:
        print("ERROR:", issue)
    for issue in warnings:
        print("WARNING:", issue)
    print("Report:", destination)
    print("Human review: verify visible subtitles, transcription, and audio sync.")
    return 1 if errors else 0


if __name__ == "__main__":
    try:
        sys.exit(run())
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print("FINAL MOVIE QC FAILED:", exc)
        sys.exit(1)
    except (KeyboardInterrupt, EOFError):
        print("Cancelled.")
        sys.exit(130)
