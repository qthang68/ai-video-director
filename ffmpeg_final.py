import json
from datetime import datetime
from pathlib import Path

# ==========================================
# PROJECT SELECTION
# ==========================================

projects_dir = Path("projects")

if not projects_dir.exists():
    raise Exception("Projects folder not found.")

project_folders = sorted(
    [p for p in projects_dir.iterdir() if p.is_dir()],
    key=lambda p: p.stat().st_mtime,
    reverse=True,
)

if not project_folders:
    raise Exception("No projects found.")

print("\n=================================")
print("AVAILABLE PROJECTS")
print("=================================\n")

for idx, project in enumerate(project_folders, start=1):
    print(f"{idx}. {project.name}")

selection = input("\nSelect project (Enter=newest): ").strip()

if selection == "":
    project_dir = project_folders[0]

elif selection.isdigit():
    project_dir = project_folders[int(selection) - 1]

else:
    matches = [p for p in project_folders if p.name == selection]

    if not matches:
        raise Exception("Project not found.")

    project_dir = matches[0]

# ==========================================
# FILES
# ==========================================

output_dir = project_dir / "output"

manifest_file = output_dir / "movie_manifest.json"

subtitle_file = output_dir / "movie.srt"

voiceover_file = output_dir / "voiceover.mp3"

video_file = output_dir / "final_video.mp4"

final_movie_file = output_dir / "movie_complete.mp4"

# ==========================================
# VALIDATION
# ==========================================

validation_errors = []

required_files = [manifest_file, subtitle_file, voiceover_file, video_file]

for file in required_files:
    if not file.exists():
        validation_errors.append(f"Missing file -> {file}")

# ==========================================
# LOAD MANIFEST
# ==========================================

ready_for_render = False

if manifest_file.exists():
    try:
        with open(manifest_file, "r", encoding="utf-8") as f:
            manifest = json.load(f)

        ready_for_render = manifest.get("ready_for_final_render", False)

    except Exception as e:
        validation_errors.append(f"Manifest error -> {e!s}")

# ==========================================
# RENDER CHECK
# ==========================================

if not ready_for_render:
    validation_errors.append("Project is not ready_for_final_render")

# ==========================================
# STOP ON ERROR
# ==========================================

if validation_errors:
    print("\n=================================")
    print("FINAL RENDER ABORTED")
    print("=================================")

    for error in validation_errors:
        print(f"⚠️ {error}")

    raise SystemExit(1)

# ==========================================
# MOCK FINAL RENDER
# ==========================================

with open(final_movie_file, "w", encoding="utf-8") as f:
    f.write(f"Project: {project_dir.name}\n\n")

    f.write(f"Video: {video_file}\n")

    f.write(f"Audio: {voiceover_file}\n")

    f.write(f"Subtitle: {subtitle_file}\n")

    f.write("\nFINAL MOVIE CREATED\n")

# ==========================================
# REPORT
# ==========================================

timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

report = {
    "project": project_dir.name,
    "generated_at": timestamp,
    "video": str(video_file),
    "audio": str(voiceover_file),
    "subtitle": str(subtitle_file),
    "output": str(final_movie_file),
    "ready": True,
}

report_file = output_dir / f"final_render_report_{timestamp}.json"

with open(report_file, "w", encoding="utf-8") as f:
    json.dump(report, f, ensure_ascii=False, indent=2)

# ==========================================
# SUMMARY
# ==========================================

print("\n=================================")
print("FINAL MOVIE CREATED")
print("=================================")

print(f"Project : {project_dir.name}")

print(f"Output  : {final_movie_file}")

print(f"Report  : {report_file}")
