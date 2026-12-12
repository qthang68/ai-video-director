"""Build movie.srt from video_jobs.json, preferring real media duration."""
# Nguyên tắc mới
# Ưu tiên actual_duration_seconds trong video_jobs.json.
# Nếu chưa có, sử dụng media_info.duration_seconds.
# Nếu chưa render video thật, sử dụng duration_seconds theo kế hoạch.
# Sắp xếp scene theo scene_number.
# Không tạo movie.srt nếu thiếu narration hoặc thời lượng không hợp lệ.
# Ghi báo cáo cho biết scene nào dùng thời lượng thực tế, scene nào dùng thời lượng kế hoạch.
# Lưu ý: Nếu project còn video mock, thời gian phụ đề chỉ là dự kiến. Cần tạo lại phụ đề sau khi render video thật.

import json
import math
import os
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECTS = ROOT / "projects"


def srt_time(seconds):
    milliseconds = round(seconds * 1000)
    hours, remainder = divmod(milliseconds, 3600000)
    minutes, remainder = divmod(remainder, 60000)
    secs, ms = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def duration_value(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) and value > 0 else None


def choose_project():
    PROJECTS.mkdir(parents=True, exist_ok=True)
    projects = sorted(
        (p for p in PROJECTS.iterdir() if p.is_dir()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if not projects:
        raise ValueError("No projects found")
    print("\nAVAILABLE PROJECTS")
    for index, project in enumerate(projects, 1):
        print(f"{index}. {project.name}")
    choice = input("Select project (Enter=newest): ").strip()
    if not choice:
        return projects[0]
    if choice.isdigit() and 1 <= int(choice) <= len(projects):
        return projects[int(choice) - 1]
    for project in projects:
        if project.name == choice:
            return project
    raise ValueError("Invalid project selection")


def resolve_path(raw, project):
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("Missing path")
    path = Path(raw)
    if path.is_absolute():
        return path
    candidates = [ROOT / path, project / path]
    return next((p for p in candidates if p.exists()), candidates[0])


def main():
    project = choose_project()
    jobs_file = project / "jobs" / "video_jobs.json"
    if not jobs_file.is_file():
        raise FileNotFoundError(jobs_file)
    jobs = json.loads(jobs_file.read_text(encoding="utf-8"))
    if not isinstance(jobs, list) or not jobs:
        raise ValueError("video_jobs.json must contain a nonempty list")

    errors = []
    entries = []
    timing_details = []
    used_numbers = set()
    for job in jobs:
        if not isinstance(job, dict):
            errors.append("Invalid job entry")
            continue
        number = job.get("scene_number")
        if type(number) is not int or number <= 0 or number in used_numbers:
            errors.append(f"Invalid or duplicate scene_number: {number}")
            continue
        used_numbers.add(number)
        try:
            narration_path = resolve_path(job.get("narration_file"), project)
            narration = narration_path.read_text(encoding="utf-8").strip()
            if not narration:
                raise ValueError("Narration is empty")
        except (OSError, ValueError) as exc:
            errors.append(f"Scene {number}: narration error: {exc}")
            continue

        actual = duration_value(job.get("actual_duration_seconds"))
        if actual is None and isinstance(job.get("media_info"), dict):
            actual = duration_value(job["media_info"].get("duration_seconds"))
        planned = duration_value(job.get("duration_seconds"))
        duration = actual if actual is not None else planned
        if duration is None:
            errors.append(f"Scene {number}: no valid duration")
            continue
        source = "actual" if actual is not None else "planned"
        entries.append((number, narration, duration, source))

    if not errors:
        numbers = sorted(used_numbers)
        missing = sorted(set(range(1, numbers[-1] + 1)) - used_numbers)
        if missing:
            errors.append(f"Missing scene numbers: {missing}")

    if errors:
        print("\nSUBTITLE GENERATION ABORTED")
        for error in errors:
            print("ERROR:", error)
        return 1

    entries.sort(key=lambda row: row[0])
    current_ms = 0
    blocks = []
    for index, (number, narration, duration, source) in enumerate(entries, 1):
        start_ms = current_ms
        current_ms += round(duration * 1000)
        blocks.append(
            f"{index}\n{srt_time(start_ms / 1000)} --> {srt_time(current_ms / 1000)}\n{narration}"
        )
        timing_details.append(
            {
                "scene_number": number,
                "duration_seconds": duration,
                "duration_source": source,
                "start_seconds": start_ms / 1000,
                "end_seconds": current_ms / 1000,
            }
        )

    output_dir = project / "output"
    output_dir.mkdir(parents=True, exist_ok=True)
    srt_file = output_dir / "movie.srt"
    temp_file = output_dir / "movie.srt.tmp"
    temp_file.write_text("\n\n".join(blocks) + "\n", encoding="utf-8-sig")
    os.replace(temp_file, srt_file)
    ready_for_final_merge = (
        len(errors) == 0
        and len(entries) > 0
        and all(item["duration_source"] == "actual" for item in timing_details)
    )
    report = {
        "project": project.name,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "subtitle_entries": len(entries),
        "duration_seconds": current_ms / 1000,
        "actual_duration_scenes": sum(
            item["duration_source"] == "actual" for item in timing_details
        ),
        "planned_duration_scenes": sum(
            item["duration_source"] == "planned" for item in timing_details
        ),
        "ready": True,
        "ready_for_final_merge": ready_for_final_merge,
        "error_count": 0,
        "scene_timings": timing_details,
    }
    report_file = output_dir / (
        "subtitle_report_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".json"
    )
    report_file.write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print("\nSUBTITLES CREATED")
    print("Project:", project.name)
    print("Entries:", len(entries))
    print("Actual timings:", report["actual_duration_scenes"])
    print("Planned timings:", report["planned_duration_scenes"])
    print("Duration:", report["duration_seconds"], "seconds")
    print("Subtitle:", srt_file)
    print("Ready For Final Merge:", ready_for_final_merge)
    print("Report:", report_file)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print("ERROR:", exc)
        raise SystemExit(1) from exc
