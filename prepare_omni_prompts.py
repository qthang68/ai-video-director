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
# SCENES
# ==========================================

scenes_dir = project_dir / "scenes"

if not scenes_dir.exists():
    raise Exception("Scenes folder not found.")

scene_folders = sorted([p for p in scenes_dir.iterdir() if p.is_dir()])

if not scene_folders:
    raise Exception("No scenes found.")

# ==========================================
# PROCESS SCENES
# ==========================================

validation_errors = []

generated_count = 0

for scene_folder in scene_folders:
    scene_file = scene_folder / "scene.json"

    if not scene_file.exists():
        validation_errors.append(f"Missing scene.json -> {scene_folder}")

        continue

    try:
        with open(scene_file, "r", encoding="utf-8") as f:
            scene_data = json.load(f)

    except Exception as e:
        validation_errors.append(f"JSON error -> {scene_file}: {e!s}")

        continue

    # ======================================
    # FIELDS
    # ======================================

    scene_reference = scene_data.get("scene_reference", "")

    scene_goal = scene_data.get("scene_goal", "")

    video_prompt = scene_data.get("video_prompt", "")

    camera_movement = scene_data.get("camera_movement", "")

    lighting = scene_data.get("lighting", "")

    character_reference = scene_data.get("character_reference", "")

    voice_emotion = scene_data.get("voice_emotion", "")

    music_style = scene_data.get("music_style", "")

    video_style = scene_data.get("video_style", "cinematic documentary")

    aspect_ratio = scene_data.get("aspect_ratio", "16:9")

    negative_prompt = scene_data.get("negative_prompt", "")

    # ======================================
    # OMNI PROMPT
    # ======================================

    omni_prompt = f"""
Cinematic documentary style.

Scene Reference:
{scene_reference}

Scene Goal:
{scene_goal}

Main Visual:

{video_prompt}

Character Consistency:

{character_reference}

Camera:

{camera_movement}

Lighting:

{lighting}

Mood:

{voice_emotion}

Audio Mood:

{music_style}

Video Style:

{video_style}

Aspect Ratio:

{aspect_ratio}

Requirements:

- Photorealistic
- Visually coherent
- Strong cinematic composition
- Consistent character appearance
- Consistent environment details
- Realistic motion
- High production value

Negative Prompt:

{negative_prompt}
"""

    omni_file = scene_folder / "omni_prompt.txt"

    with open(omni_file, "w", encoding="utf-8") as f:
        f.write(omni_prompt.strip())

    generated_count += 1

    print(f"✅ {scene_folder.name}")

# ==========================================
# REPORT
# ==========================================

output_dir = project_dir / "output"

output_dir.mkdir(exist_ok=True)

timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

report = {
    "project": project_dir.name,
    "generated_prompts": generated_count,
    "error_count": len(validation_errors),
    "ready": len(validation_errors) == 0,
    "generated_at": timestamp,
    "errors": validation_errors,
}

report_file = output_dir / f"omni_prompt_report_{timestamp}.json"

with open(report_file, "w", encoding="utf-8") as f:
    json.dump(report, f, ensure_ascii=False, indent=2)

# ==========================================
# SUMMARY
# ==========================================

print("\n=================================")
print("OMNI PROMPTS CREATED")
print("=================================")

print(f"Project : {project_dir.name}")

print(f"Generated : {generated_count}")

print(f"Errors : {len(validation_errors)}")

print(f"Report : {report_file}")

if validation_errors:
    for error in validation_errors:
        print(f"⚠️ {error}")

else:
    print("\n✅ Ready for Gemini Omni rendering.")
