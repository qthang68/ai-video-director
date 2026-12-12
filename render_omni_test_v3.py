import json
import os
import time
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types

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
# PROMPT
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

timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

response_file = output_dir / f"omni_video_test_{timestamp}.json"

# ==========================================
# GENERATE
# ==========================================

print("\nSubmitting video request...")

try:
    operation = client.models.generate_videos(
        model="gemini-omni-flash-preview",
        source=types.GenerateVideosSource(prompt=prompt),
    )

    print("\nRequest submitted.")

    print("\nPolling operation...")

    while not operation.done:
        print("Waiting...")

        time.sleep(10)

        operation = client.operations.get(operation)

    print("\nOperation completed.")

    response_data = {
        "success": True,
        "operation_type": str(type(operation)),
        "operation": str(operation),
        "response": str(operation.response),
    }

except Exception as e:
    response_data = {"success": False, "error": str(e)}

# ==========================================
# SAVE
# ==========================================

with open(response_file, "w", encoding="utf-8") as f:
    json.dump(response_data, f, ensure_ascii=False, indent=2)

print(f"\nSaved:\n{response_file}")
