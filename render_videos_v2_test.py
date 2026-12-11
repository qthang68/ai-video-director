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

project_folders = sorted(
    [p for p in projects_dir.iterdir() if p.is_dir()],
    key=lambda p: p.stat().st_mtime,
    reverse=True,
)

if not project_folders:
    raise Exception("No projects found.")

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
# LOAD PROMPT
# ==========================================

prompt_file = project_dir / "scenes" / "scene_001" / "omni_prompt.txt"

if not prompt_file.exists():
    raise Exception(f"Missing {prompt_file}")

prompt = prompt_file.read_text(encoding="utf-8")

# ==========================================
# OUTPUT
# ==========================================

output_dir = project_dir / "output"

output_dir.mkdir(exist_ok=True)

# ==========================================
# TEST REQUEST
# ==========================================

print("\nSending request...")

try:
    response = client.models.generate_content(
        model="gemini-omni-flash-preview", contents=prompt
    )

    result = {
        "success": True,
        "model": "gemini-omni-flash-preview",
        "response_text": getattr(response, "text", None),
        "raw_response": str(response),
    }

except Exception as e:
    result = {"success": False, "error": str(e)}

# ==========================================
# SAVE
# ==========================================

timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

result_file = output_dir / f"render_test_{timestamp}.json"

with open(result_file, "w", encoding="utf-8") as f:
    json.dump(result, f, ensure_ascii=False, indent=2)

print(f"\nSaved:\n{result_file}")
