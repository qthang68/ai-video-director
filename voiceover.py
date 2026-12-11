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

print("\nSelection Options:")
print("Enter = newest project")
print("Number = select by number")
print("Project name = exact match")

selection = input("\nSelect project: ").strip()

# ==========================================
# RESOLVE PROJECT
# ==========================================

if selection == "":
    project_dir = project_folders[0]

elif selection.isdigit():
    index = int(selection)

    if index < 1 or index > len(project_folders):
        raise Exception("Invalid project number.")

    project_dir = project_folders[index - 1]

else:
    matches = [p for p in project_folders if p.name == selection]

    if not matches:
        raise Exception(f"Project not found: {selection}")

    project_dir = matches[0]

print(f"\nUsing project:\n{project_dir.name}")

# ==========================================
# LOAD JOBS
# ==========================================

job_file = project_dir / "jobs" / "video_jobs.json"

if not job_file.exists():
    raise Exception("video_jobs.json not found.")

with open(job_file, "r", encoding="utf-8") as f:
    jobs = json.load(f)

# ==========================================
# OUTPUT
# ==========================================

output_dir = project_dir / "output"

output_dir.mkdir(exist_ok=True)

voiceover_file = output_dir / "voiceover.txt"

# ==========================================
# BUILD VOICEOVER
# ==========================================

voiceover_lines = []

validation_errors = []

jobs = sorted(jobs, key=lambda x: x["scene_number"])

for job in jobs:
    narration_file = Path(job["narration_file"])

    # --------------------------------------
    # FILE VALIDATION
    # --------------------------------------

    if not narration_file.exists():
        validation_errors.append(f"Missing narration.txt -> {narration_file}")

        continue

    # --------------------------------------
    # LOAD NARRATION
    # --------------------------------------

    try:
        with open(narration_file, "r", encoding="utf-8") as f:
            narration = f.read().strip()

    except Exception as e:
        validation_errors.append(f"Read error -> {narration_file}: {e!s}")

        continue

    # --------------------------------------
    # VALIDATION
    # --------------------------------------

    if not narration:
        validation_errors.append(f"Empty narration -> {narration_file}")

        continue

    voiceover_lines.append(narration)

# ==========================================
# VALIDATION CHECK
# ==========================================

if validation_errors:
    print("\n=================================")
    print("VOICEOVER GENERATION ABORTED")
    print("=================================")

    for error in validation_errors:
        print(f"⚠️ {error}")

    raise SystemExit(1)

# ==========================================
# SAVE VOICEOVER
# ==========================================

full_script = "\n\n".join(voiceover_lines)

with open(voiceover_file, "w", encoding="utf-8") as f:
    f.write(full_script)

# ==========================================
# REPORT
# ==========================================

timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

report_file = output_dir / f"voiceover_report_{timestamp}.json"

report = {
    "project": project_dir.name,
    "total_sections": len(voiceover_lines),
    "error_count": 0,
    "ready": True,
    "generated_at": timestamp,
}

with open(report_file, "w", encoding="utf-8") as f:
    json.dump(report, f, ensure_ascii=False, indent=2)

# ==========================================
# SUMMARY
# ==========================================

print("\n=================================")
print("VOICEOVER CREATED")
print("=================================")

print(f"Project : {project_dir.name}")

print(f"Sections: {len(voiceover_lines)}")

print(f"Script  : {voiceover_file}")

print(f"Report  : {report_file}")

print("\n✅ Ready for TTS generation.")
