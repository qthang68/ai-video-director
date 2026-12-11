import json
from datetime import datetime
from pathlib import Path

# ==========================================
# PROJECT SELECTION
# ==========================================

projects_dir = Path("projects")

projects_dir.mkdir(parents=True, exist_ok=True)

projects = sorted(
    [p for p in projects_dir.iterdir() if p.is_dir()],
    key=lambda p: p.stat().st_mtime,
    reverse=True,
)

if not projects:
    raise Exception("No projects found.")

print("\n=================================")
print("AVAILABLE PROJECTS")
print("=================================\n")

for idx, project in enumerate(projects, start=1):
    print(f"{idx}. {project.name}")

selection = input("\nSelect project (Enter=newest): ").strip()

if selection == "":
    project_dir = projects[0]

elif selection.isdigit():
    project_dir = projects[int(selection) - 1]

else:
    matches = [p for p in projects if p.name == selection]

    if not matches:
        raise Exception("Project not found.")

    project_dir = matches[0]

print(f"\nUsing project:\n{project_dir.name}")

# ==========================================
# FILES
# ==========================================

jobs_file = project_dir / "jobs" / "video_jobs.json"

if not jobs_file.exists():
    raise Exception("video_jobs.json not found.")

# ==========================================
# LOAD JOBS
# ==========================================

with open(jobs_file, "r", encoding="utf-8") as f:
    jobs = json.load(f)

# ==========================================
# BUILD MANIFEST
# ==========================================

manifest = {
    "manifest_version": "1.2",
    "render_engine": "mock",
    "project": project_dir.name,
    "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    "scene_count": len(jobs),
    "completed": 0,
    "pending": 0,
    "rendering": 0,
    "failed": 0,
    "completion_rate": 0,
    "failed_scenes": [],
    "scenes": {},
}

failed_scene_ids = []

for job in jobs:
    scene_id = job.get("job_id", "unknown")

    status = job.get("status", "pending")

    if status == "completed":
        manifest["completed"] += 1

    elif status == "pending":
        manifest["pending"] += 1

    elif status == "rendering":
        manifest["rendering"] += 1

    else:
        manifest["failed"] += 1
        failed_scene_ids.append(scene_id)

    duration_seconds = 0

    scene_json = job.get("scene_json")

    if scene_json:
        try:
            with open(scene_json, "r", encoding="utf-8") as f:
                scene_data = json.load(f)

            duration_seconds = scene_data.get("duration_seconds", 0)

        except:
            pass

        video_exists = (
            Path(job.get("output_video", "")).exists()
            if job.get("output_video")
            else False
        )

        scene_health = "OK" if video_exists else "MISSING_VIDEO"

        manifest["scenes"][scene_id] = {
            "scene_number": job.get("scene_number"),
            "status": status,
            "retry_count": job.get("retry_count", 0),
            "last_error": job.get("last_error"),
            "started_at": job.get("started_at"),
            "completed_at": job.get("completed_at"),
            "duration_seconds": duration_seconds,
            "render_duration_seconds": job.get("render_duration_seconds"),
            "prompt_file": job.get("prompt_file"),
            "output_video": job.get("output_video"),
            "video_exists": video_exists,
            "health": scene_health,
        }

all_videos_exist = True

for scene in manifest["scenes"].values():
    if not scene["video_exists"]:
        all_videos_exist = False

        break

# ==========================================
# HEALTH
# ==========================================

manifest["ready_for_render"] = (
    manifest["failed"] == 0
    and manifest["pending"] == 0
    and manifest["rendering"] == 0
    and manifest["completed"] > 0
)

manifest["ready_for_merge"] = manifest["ready_for_render"] and all_videos_exist

manifest["completion_rate"] = 0

if manifest["scene_count"] > 0:
    manifest["completion_rate"] = round(
        (manifest["completed"] / manifest["scene_count"]) * 100, 1
    )


manifest["failed_scenes"] = failed_scene_ids


# ==========================================
# SAVE
# ==========================================

output_dir = project_dir / "output"

output_dir.mkdir(exist_ok=True)

manifest_file = output_dir / "render_manifest.json"

with open(manifest_file, "w", encoding="utf-8") as f:
    json.dump(manifest, f, ensure_ascii=False, indent=2)

# ==========================================
# SUMMARY
# ==========================================

print("\n=================================")
print("RENDER MANIFEST CREATED")
print("=================================")

print(f"Project      : {project_dir.name}")


print(f"Scenes       : {manifest['scene_count']}")

print(f"Completed    : {manifest['completed']}")

print(f"Pending      : {manifest['pending']}")

print(f"Rendering    : {manifest['rendering']}")

print(f"Failed       : {manifest['failed']}")

print(f"Ready Render : {manifest['ready_for_render']}")

print(f"Ready Merge  : {manifest['ready_for_merge']}")

print(f"Manifest     : {manifest_file}")
