import json
import os
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from google import genai

# ==========================================
# ENV
# ==========================================

load_dotenv()

api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    raise Exception("GEMINI_API_KEY not found.")

client = genai.Client(api_key=api_key)

# ==========================================
# PROJECT SELECTION
# ==========================================

projects_dir = Path("projects")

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
# SCENE
# ==========================================

scene_dir = project_dir / "scenes" / "scene_001"

prompt_file = scene_dir / "omni_prompt.txt"

if not prompt_file.exists():
    raise Exception(f"Missing {prompt_file}")

prompt = prompt_file.read_text(encoding="utf-8")

# ==========================================
# OUTPUT
# ==========================================

output_dir = project_dir / "output"

output_dir.mkdir(exist_ok=True)

timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

result_file = output_dir / f"omni_test_{timestamp}.json"

# ==========================================
# REQUEST
# ==========================================

print("\nSending request...")

result = {}

try:
    response = client.models.generate_content(
        model="gemini-omni-flash-preview", contents=prompt
    )

    result["success"] = True

    result["model"] = "gemini-omni-flash-preview"

    result["response_type"] = str(type(response))

    result["text"] = getattr(response, "text", None)

    result["raw"] = str(response)

    print("\nSUCCESS")

except Exception as e:
    result["success"] = False

    result["error"] = str(e)

    print(f"\nFAILED:\n{e}")

# ==========================================
# SAVE
# ==========================================

with open(result_file, "w", encoding="utf-8") as f:
    json.dump(result, f, ensure_ascii=False, indent=2)

print(f"\nSaved:\n{result_file}")
