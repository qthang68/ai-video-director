"""Create a safe, one-scene test project for AI Video Director.

No API calls, no mock MP4. Run: py test_project_generator.py
Can also import create_test_project(...) from Streamlit.
"""

# 1. Chức năng
# Script tự động tạo project thử nghiệm với:
# Chủ đề: Future Earth 2050
# Ngôn ngữ: English
# Số scene: 1
# Thời lượng: 10 giây
# Độ phân giải: 720p
# Render Engine: Gemini Omni
# Trạng thái: pending
# Đặc biệt:
# ✅ Không gọi Gemini API.
# ✅ Không phát sinh chi phí render.
# ✅ Không tạo MP4 mock.
# ✅ Không ghi đè project đã tồn tại.
# ✅ Tương thích cấu trúc dữ liệu của render_service.py.

import argparse
import json
import re
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECTS = ROOT / "projects"


def write_json(path, value):
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def create_test_project(
    name="future_earth_2050",
    topic="Future Earth 2050",
    description="A cinematic look at sustainable cities in 2050.",
    language="English",
    prompt=None,
    narration=None,
):
    if not re.fullmatch(r"[a-z][a-z0-9_]{2,63}", name):
        raise ValueError(
            "Project name must be 3-64 lowercase letters, numbers or underscores, starting with a letter"
        )
    if not topic.strip() or not description.strip():
        raise ValueError("Topic and description are required")
    if len(topic) > 160 or len(description) > 2000:
        raise ValueError("Topic or description too long")
    prompt = prompt or (
        "A cinematic aerial journey through a sustainable city in the year 2050. "
        "Green skyscrapers, solar rooftops, vertical gardens, clean public transport, "
        "warm morning sunlight, smooth camera movement, photorealistic architecture. "
        "A calm English narrator introduces the future of sustainable living. "
        "One coherent continuous scene, no on-screen text, 16:9, 720p."
    )
    narration = (
        narration
        or "By 2050, our cities may become greener, cleaner, and more connected to nature."
    )
    if not prompt.strip() or not narration.strip():
        raise ValueError("Prompt and narration must not be empty")
    PROJECTS.mkdir(parents=True, exist_ok=True)
    project = PROJECTS / name
    # Fail closed: never overwrite or merge into an existing project.
    project.mkdir(exist_ok=False)
    try:
        scene = project / "scenes" / "scene_001"
        scene.mkdir(parents=True)
        (project / "jobs").mkdir()
        (project / "output").mkdir()
        timestamp = datetime.now(UTC).isoformat(timespec="seconds")
        write_json(
            project / "project.json",
            {
                "name": name,
                "title": topic,
                "topic": topic,
                "description": description,
                "language": language,
                "scene_count": 1,
                "duration_seconds": 10,
                "resolution": "720p",
                "render_engine": "gemini_omni",
                "created_at": timestamp,
                "test_project": True,
            },
        )
        write_json(
            scene / "scene.json",
            {
                "scene_number": 1,
                "scene_reference": "SCENE_01_FUTURE_CITY",
                "title": "Future City",
                "scene_goal": description,
                "duration_seconds": 10,
                "narration": narration,
                "visual_prompt": prompt,
            },
        )
        (scene / "prompt.txt").write_text(prompt + "\n", encoding="utf-8")
        (scene / "omni_prompt.txt").write_text(prompt + "\n", encoding="utf-8")
        (scene / "narration.txt").write_text(narration + "\n", encoding="utf-8")
        relative = Path("projects") / name / "scenes" / "scene_001"
        job = {
            "job_id": "scene_001",
            "status": "pending",
            "scene_number": 1,
            "scene_reference": "SCENE_01_FUTURE_CITY",
            "scene_goal": description,
            "duration_seconds": 10,
            "prompt_file": str(relative / "prompt.txt"),
            "narration_file": str(relative / "narration.txt"),
            "scene_json": str(relative / "scene.json"),
            "output_video": str(relative / "video.mp4"),
            "retry_count": 0,
            "render_attempts": 0,
            "last_error": None,
            "started_at": None,
            "completed_at": None,
            "render_duration_seconds": None,
            "actual_duration_seconds": None,
            "duration_difference_seconds": None,
        }
        write_json(project / "jobs" / "video_jobs.json", [job])
        write_json(
            project / "output" / "render_manifest.json",
            {
                "manifest_version": "1.2",
                "project": name,
                "render_engine": "gemini_omni",
                "generated_at": timestamp,
                "scene_count": 1,
                "completed": 0,
                "pending": 1,
                "rendering": 0,
                "failed": 0,
                "completion_rate": 0.0,
                "ready_for_merge": False,
                "scenes": {
                    "scene_001": {
                        "scene_number": 1,
                        "status": "pending",
                        "output_video": job["output_video"],
                        "video_exists": False,
                    }
                },
            },
        )
        return project
    except Exception:
        # Remove only this newly-created directory on failure.
        import shutil

        shutil.rmtree(project)
        raise


def main():
    parser = argparse.ArgumentParser(
        description="Create a free, one-scene test project"
    )
    parser.add_argument("--name", default="future_earth_2050")
    parser.add_argument("--topic", default="Future Earth 2050")
    parser.add_argument(
        "--description", default="A cinematic look at sustainable cities in 2050."
    )
    args = parser.parse_args()
    project = create_test_project(args.name, args.topic, args.description)
    print("PROJECT CREATED:", project)
    print("Scene: scene_001 (pending)")
    print("Gemini requests sent: 0")
    print('Next: inspect_scene(project_name, "scene_001")')


if __name__ == "__main__":
    main()
