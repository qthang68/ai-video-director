import json
import shutil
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
    raise Exception("No project found.")

print("\n=================================")
print("AVAILABLE PROJECTS")
print("=================================\n")

for index, project in enumerate(project_folders, start=1):
    print(f"{index}. {project.name}")

print("\nSelection options:")
print("  Enter       = newest project")
print("  Number      = select by number")
print("  ProjectName = exact project name")

selection = input("\nSelect project: ").strip()

# ==========================================
# FIND PROJECT
# ==========================================

if selection == "":
    selected_project = project_folders[0]

    print(f"\nUsing newest project:\n{selected_project.name}")

elif selection.isdigit():
    project_index = int(selection)

    if project_index < 1 or project_index > len(project_folders):
        raise Exception("Invalid project number.")

    selected_project = project_folders[project_index - 1]

    print(f"\nUsing project:\n{selected_project.name}")

else:
    matching_projects = [p for p in project_folders if p.name == selection]

    if not matching_projects:
        raise Exception(f"Project not found: {selection}")

    selected_project = matching_projects[0]

    print(f"\nUsing project:\n{selected_project.name}")

# ==========================================
# LOAD VIDEO PLAN
# ==========================================

video_plan_file = selected_project / "video_plan.json"

if not video_plan_file.exists():
    raise Exception(f"Missing file: {video_plan_file}")

with open(video_plan_file, "r", encoding="utf-8") as f:
    video_plan = json.load(f)

# ==========================================
# SCENES FOLDER MANAGEMENT
# ==========================================

scenes_dir = selected_project / "scenes"

if scenes_dir.exists():
    existing_items = list(scenes_dir.iterdir())

    if existing_items:
        print("\n⚠️ Scenes folder already contains files.")

        print(f"\nFolder:\n{scenes_dir}")

        print("\nChoose action:")

        print("1. Overwrite existing scenes")

        print("2. Backup existing scenes")

        print("3. Cancel")

        choice = input("\nSelect option (1/2/3): ").strip()

        # ------------------------------
        # OPTION 1
        # ------------------------------

        if choice == "1":
            for item in existing_items:
                if item.is_dir():
                    shutil.rmtree(item)

                else:
                    item.unlink()

            print("\n🗑 Existing scenes removed.")

        # ------------------------------
        # OPTION 2
        # ------------------------------

        elif choice == "2":
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

            backup_dir = selected_project / f"scenes_backup_{timestamp}"

            scenes_dir.rename(backup_dir)

            print(f"\n📦 Backup created:\n{backup_dir}")

            scenes_dir.mkdir(exist_ok=True)

        # ------------------------------
        # OPTION 3
        # ------------------------------

        else:
            print("\nOperation cancelled.")

            raise SystemExit(0)

else:
    scenes_dir.mkdir(exist_ok=True)

# ==========================================
# PROJECT INFO
# ==========================================

project_info = {
    "title": video_plan.get("title", ""),
    "topic": video_plan.get("topic", ""),
    "total_scenes": video_plan.get("total_scenes", 0),
}

# ==========================================
# EXPORT SCENES
# ==========================================

for scene in video_plan["scenes"]:
    scene_number = scene.get("scene_number", 0)

    scene_folder = scenes_dir / f"scene_{scene_number:03d}"

    scene_folder.mkdir(exist_ok=True)

    # --------------------------------------
    # SCENE DATA
    # --------------------------------------

    scene_data = {
        "project": project_info,
        "scene_number": scene_number,
        "scene_reference": scene.get("scene_reference", ""),
        "scene_goal": scene.get("scene_goal", ""),
        "duration_seconds": scene.get("duration_seconds", 10),
        "narration": scene.get("narration", ""),
        "video_prompt": scene.get("video_prompt", ""),
        "camera_movement": scene.get("camera_movement", ""),
        "lighting": scene.get("lighting", ""),
        "music_style": scene.get("music_style", ""),
        "transition": scene.get("transition", ""),
        "voice_emotion": scene.get("voice_emotion", ""),
        "character_reference": scene.get("character_reference", ""),
        "video_style": scene.get("video_style", "cinematic documentary"),
        "aspect_ratio": scene.get("aspect_ratio", "16:9"),
        "negative_prompt": scene.get("negative_prompt", ""),
    }

    # --------------------------------------
    # SAVE scene.json
    # --------------------------------------

    with open(scene_folder / "scene.json", "w", encoding="utf-8") as f:
        json.dump(scene_data, f, ensure_ascii=False, indent=2)

    # --------------------------------------
    # SAVE narration.txt
    # --------------------------------------

    with open(scene_folder / "narration.txt", "w", encoding="utf-8") as f:
        f.write(scene_data["narration"])

    # --------------------------------------
    # SAVE prompt.txt
    # --------------------------------------

    prompt_text = f"""
Scene Reference:
{scene_data["scene_reference"]}

Scene Goal:
{scene_data["scene_goal"]}

Video Prompt:
{scene_data["video_prompt"]}

Camera Movement:
{scene_data["camera_movement"]}

Lighting:
{scene_data["lighting"]}

Music Style:
{scene_data["music_style"]}

Voice Emotion:
{scene_data["voice_emotion"]}

Character Reference:
{scene_data["character_reference"]}

Video Style:
{scene_data["video_style"]}

Aspect Ratio:
{scene_data["aspect_ratio"]}

Negative Prompt:
{scene_data["negative_prompt"]}
"""

    with open(scene_folder / "prompt.txt", "w", encoding="utf-8") as f:
        f.write(prompt_text.strip())

    print(f"✅ Exported Scene {scene_number:03d}")

# ==========================================
# SUMMARY
# ==========================================

print("\n=================================")
print("SCENE EXPORT COMPLETED")
print("=================================")

print(f"Project : {selected_project.name}")

print(f"Scenes  : {len(video_plan['scenes'])}")

print(f"Output  : {scenes_dir}")
