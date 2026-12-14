"""Merge validated real scene videos using FFmpeg. Python 3.10+."""
# Quy trình backend
# merge_videos.py sẽ:
# Kiểm tra lại Merge Preflight v2.
# Đọc đúng 10 phiên bản video đã chọn.
# Chuẩn hóa video về 1280 × 720, 30 FPS.
# Chuẩn hóa âm thanh.
# Ghép các scene theo thứ tự.
# Kiểm tra kết quả bằng FFprobe.
# Xuất video hoàn chỉnh.
# Không phát sinh request Gemini API.

import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECTS_DIR = ROOT / "projects"
WIDTH, HEIGHT, FPS = 1280, 720, 30
DURATION_TOLERANCE = 1.0


def select_project():
    if not PROJECTS_DIR.is_dir():
        raise ValueError(f"Missing projects directory: {PROJECTS_DIR}")
    projects = sorted(
        (p for p in PROJECTS_DIR.iterdir() if p.is_dir()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if not projects:
        raise ValueError("No projects found")
    print("\nAVAILABLE PROJECTS")
    for index, project in enumerate(projects, 1):
        print(f"{index}. {project.name}")
    while True:
        choice = input("Select project (Enter=newest, Q=quit): ").strip()
        if choice.lower() == "q":
            return None
        if not choice:
            return projects[0]
        if choice.isdigit() and 1 <= int(choice) <= len(projects):
            return projects[int(choice) - 1]
        match = next((p for p in projects if p.name == choice), None)
        if match:
            return match
        print("Invalid selection.")


def read_json(path):
    with path.open("r", encoding="utf-8") as stream:
        return json.load(stream)


def resolve_path(raw, project):
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("Missing output_video path")
    path = Path(raw)
    if path.is_absolute():
        return path.resolve()
    candidates = [ROOT / path, project / path]
    return next(
        (p.resolve() for p in candidates if p.exists()), candidates[0].resolve()
    )


def probe(path):
    if not path.is_file() or path.stat().st_size < 1024:
        raise ValueError("Missing, empty, or mock video")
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
        raise ValueError("FFprobe failed: " + result.stderr.strip()[:250])
    data = json.loads(result.stdout)
    streams = data.get("streams", [])
    video = next(
        (stream for stream in streams if stream.get("codec_type") == "video"), None
    )
    if video is None:
        raise ValueError("No video stream")
    duration = float(data.get("format", {}).get("duration") or 0)
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Invalid media duration")
    return {
        "duration": duration,
        "codec": video.get("codec_name"),
        "width": video.get("width"),
        "height": video.get("height"),
        "has_audio": any(stream.get("codec_type") == "audio" for stream in streams),
    }


def newest_subtitle_report(project):
    reports = sorted(
        (project / "output").glob("subtitle_report_*.json"),
        key=lambda p: (p.stat().st_mtime_ns, p.name),
        reverse=True,
    )
    if not reports:
        raise ValueError("Missing subtitle report. Run subtitles.py first.")
    path = reports[0]
    report = read_json(path)
    if not isinstance(report, dict) or report.get("project") != project.name:
        raise ValueError("Subtitle report has invalid structure or project")
    if (
        report.get("ready") is not True
        or report.get("ready_for_final_merge") is not True
    ):
        raise ValueError(
            "Subtitle report is not ready_for_final_merge. Render remaining scenes and rerun subtitles.py."
        )
    if not (project / "output" / "movie.srt").is_file():
        raise ValueError("Missing movie.srt")
    return path, report


def validate(project):
    errors = []
    jobs_file = project / "jobs" / "video_jobs.json"
    try:
        jobs = read_json(jobs_file)
        if not isinstance(jobs, list) or not jobs:
            raise ValueError("video_jobs.json must contain a nonempty list")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return [], None, None, [f"Jobs: {exc}"]
    try:
        subtitle_path, subtitle_report = newest_subtitle_report(project)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        subtitle_path, subtitle_report = None, None
        errors.append(f"Subtitles: {exc}")
    seen = set()
    items = []
    for index, job in enumerate(jobs, 1):
        if not isinstance(job, dict):
            errors.append(f"Job {index}: invalid object")
            continue
        number = job.get("scene_number")
        label = job.get("job_id", f"job_{index}")
        if type(number) is not int or number <= 0 or number in seen:
            errors.append(f"{label}: invalid or duplicate scene_number {number}")
            continue
        seen.add(number)
        if job.get("status") != "completed":
            errors.append(f"{label}: status is {job.get('status')}, expected completed")
            continue
        try:
            path = resolve_path(job.get("output_video"), project)
            if (project / "scenes").resolve() not in path.parents:
                raise ValueError("Video path outside project scenes directory")
            # Movie-only approved replacement; never alter the Gemini source or job manifest.
            from video_version_manager import selected

            filename = selected(project, label)
            candidate = (project / "scenes" / label / filename).resolve()
            if candidate.parent != (project / "scenes" / label).resolve():
                raise ValueError("Unsafe selected video path")
            path = candidate
            info = probe(path)
            actual = job.get("actual_duration_seconds")
            if (
                type(actual) not in (int, float)
                or not math.isfinite(actual)
                or actual <= 0
            ):
                raise ValueError(
                    "Missing actual_duration_seconds; update job from FFprobe"
                )
            if abs(actual - info["duration"]) > DURATION_TOLERANCE:
                raise ValueError("Job actual_duration_seconds differs from FFprobe")
            items.append((number, label, path, info))
        except (
            OSError,
            ValueError,
            subprocess.TimeoutExpired,
            json.JSONDecodeError,
        ) as exc:
            errors.append(f"{label}: {exc}")
    if seen and sorted(seen) != list(range(1, max(seen) + 1)):
        errors.append("Scene numbers are not contiguous starting from 1")
    if len(items) != len(jobs):
        errors.append(f"Validated videos: {len(items)} / {len(jobs)}")
    if subtitle_report is not None:
        if subtitle_report.get("subtitle_entries") != len(jobs):
            errors.append("Subtitle entry count does not match job count")
        actual_sum = sum(item[3]["duration"] for item in items)
        if (
            len(items) == len(jobs)
            and abs(float(subtitle_report.get("duration_seconds", 0)) - actual_sum)
            > DURATION_TOLERANCE
        ):
            errors.append(
                "Subtitle total duration does not match FFprobe video durations"
            )
    return sorted(items), subtitle_path, subtitle_report, errors


def run_ffmpeg(command):
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode:
        raise RuntimeError(
            result.stderr[-1800:] or f"FFmpeg exit code {result.returncode}"
        )


def main():
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        print("FFmpeg and FFprobe must be available on PATH.")
        return 1
    project = select_project()
    if project is None:
        return 0
    from merge_preflight_v2 import check

    readiness = check(project)
    if not readiness["ready"]:
        print("MERGE PREFLIGHT V2 BLOCKED")
        for error in readiness["errors"]:
            print("ERROR:", error)
        return 1
    videos, subtitle_path, subtitle_report, errors = validate(project)
    if errors:
        print("\nMERGE ABORTED")
        for error in errors:
            print("ERROR:", error)
        print("No output was created or overwritten.")
        return 1
    output_dir = project / "output"
    output_dir.mkdir(parents=True, exist_ok=True)
    destination = output_dir / "final_video.mp4"
    print(f"\nValidated {len(videos)} real videos. Subtitle report: {subtitle_path}")
    print("Video output:", destination)
    if destination.exists():
        if (
            input("Existing final_video.mp4 will be replaced. Type REPLACE: ").strip()
            != "REPLACE"
        ):
            print("Cancelled. Existing file unchanged.")
            return 0
    else:
        if input("Merge validated videos? Type YES: ").strip() != "YES":
            print("Cancelled.")
            return 0
    start = datetime.now()
    # All intermediate files stay in a temporary directory, never in output/.
    try:
        with tempfile.TemporaryDirectory(prefix="ai_video_merge_") as work:
            work = Path(work)
            segments = []
            for index, (_, label, path, info) in enumerate(videos, 1):
                normalized = work / f"segment_{index:04d}.mp4"
                video_filter = (
                    f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,"
                    f"pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={FPS}"
                )
                cmd = [
                    "ffmpeg",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-y",
                    "-i",
                    str(path),
                ]
                if not info["has_audio"]:
                    cmd += [
                        "-f",
                        "lavfi",
                        "-i",
                        "anullsrc=channel_layout=stereo:sample_rate=48000",
                    ]
                cmd += [
                    "-map",
                    "0:v:0",
                    "-map",
                    "0:a:0" if info["has_audio"] else "1:a:0",
                    "-vf",
                    video_filter,
                    "-c:v",
                    "libx264",
                    "-preset",
                    "medium",
                    "-crf",
                    "20",
                    "-pix_fmt",
                    "yuv420p",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "192k",
                    "-ar",
                    "48000",
                    "-ac",
                    "2",
                    "-shortest",
                    "-movflags",
                    "+faststart",
                    str(normalized),
                ]
                print(f"Normalizing {index}/{len(videos)}: {label}")
                run_ffmpeg(cmd)
                probe(normalized)
                segments.append(normalized)
            concat_list = work / "concat.txt"
            concat_list.write_text(
                "".join(f"file '{str(p).replace(chr(92), '/')}'\n" for p in segments),
                encoding="utf-8",
            )
            merged = work / "merged.mp4"
            run_ffmpeg(
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-y",
                    "-f",
                    "concat",
                    "-safe",
                    "0",
                    "-i",
                    str(concat_list),
                    "-c",
                    "copy",
                    "-movflags",
                    "+faststart",
                    str(merged),
                ]
            )
            final_info = probe(merged)
            # Copy into output directory before atomic replacement, preserving existing output on failure.
            staged = output_dir / "final_video.pending.mp4"
            if staged.exists():
                raise RuntimeError(f"Staging file already exists: {staged}")
            try:
                shutil.copy2(merged, staged)
                probe(staged)
                os.replace(staged, destination)
            finally:
                staged.unlink(missing_ok=True)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print("\nMERGE FAILED:", exc)
        print("Existing final_video.mp4 was not replaced.")
        return 1
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    report = {
        "project": project.name,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "mode": "real_ffmpeg",
        "merged_videos": len(videos),
        "video_file": str(destination),
        "duration_seconds": final_info["duration"],
        "video_codec": final_info["codec"],
        "has_audio": final_info["has_audio"],
        "subtitle_report": str(subtitle_path),
        "elapsed_seconds": round((datetime.now() - start).total_seconds(), 2),
        "ready_for_real_merge": True,
        "error_count": 0,
        "errors": [],
    }
    report_file = output_dir / f"merge_report_{timestamp}.json"
    report_file.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("\nMERGE COMPLETE")
    print("Output:", destination)
    print("Duration:", final_info["duration"], "seconds")
    print("Report:", report_file)
    print("Subtitles were validated but not burned into the video.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        print("\nCancelled.")
        sys.exit(130)
