# Dưới đây là phiên bản video_agent.py hoàn chỉnh đã bổ sung:
# Đọc API Key từ .env
# Fallback nhiều model
# Parse JSON
# Tạo thư mục dự án theo chủ đề
# Thêm timestamp
# Lưu video_plan.json vào thư mục riêng
# Hiển thị đường dẫn project sau khi hoàn thành

import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from google import genai

# ==========================================
# LOAD ENVIRONMENT VARIABLES
# ==========================================

load_dotenv()

api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    raise ValueError("GEMINI_API_KEY not found in .env file")

# ==========================================
# CREATE GEMINI CLIENT
# ==========================================

client = genai.Client(api_key=api_key)

# ==========================================
# FALLBACK MODELS
# ==========================================

MODELS = [
    "gemini-3.6-flash",
    "gemini-3.5-flash",
    "gemini-3.7-flash",
    "gemini-3.8-flash",
]

# ==========================================
# USER INPUT
# ==========================================

topic = input("\nNhap chu de video: ").strip()

# ==========================================
# CREATE PROJECT NAME
# ==========================================

project_name = topic.lower()

project_name = re.sub(r"[^a-z0-9]+", "_", project_name)

project_name = project_name.strip("_")

timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

project_folder_name = f"{project_name}_{timestamp}"

# ==========================================
# CREATE PROJECT FOLDER
# ==========================================

project_dir = Path("projects") / project_folder_name

project_dir.mkdir(parents=True, exist_ok=True)

# ==========================================
# PROMPT
# ==========================================

prompt = f"""
You are an expert AI Video Director and Video Production Planner.

Create a cinematic documentary video plan.

TOPIC:
{topic}

VIDEO REQUIREMENTS:

- Total duration: approximately 2 minutes
- Total scenes: 10
- Each scene duration: 10-15 seconds
- Maintain story continuity across scenes
- Maintain visual consistency across scenes
- Keep the same artistic style throughout the video

For each scene generate:

- scene_number
- scene_reference
- scene_goal
- duration_seconds
- narration
- video_prompt
- camera_movement
- lighting
- music_style
- transition
- voice_emotion
- character_reference
- video_style
- aspect_ratio
- negative_prompt

Rules:

character_reference:
Main character, object, or visual element that must remain visually consistent across scenes.

scene_reference:
Short unique identifier for the scene.

scene_goal:
Describe the purpose of the scene in the story.

video_style:
Always use "cinematic documentary".

aspect_ratio:
Always use "16:9".

negative_prompt:
Include:
text, subtitles, watermark, logo, blurry, low quality,
distorted face, extra fingers, duplicate objects,
artifacts, cropped image, noisy image.

video_prompt:
Must be highly detailed and suitable for AI video generation.

Include:
- environment
- subject
- action
- mood
- visual quality

IMPORTANT:

- Return ONLY valid JSON.
- Do NOT return markdown.
- Do NOT return code fences.
- Do NOT use triple backticks.
- Do NOT add explanations before or after JSON.

JSON schema:

{{
  "title": "",
  "topic": "",
  "total_scenes": 10,
  "scenes": [
    {{
      "scene_number": 1,
      "scene_reference": "",
      "scene_goal": "",
      "duration_seconds": 12,
      "narration": "",
      "video_prompt": "",
      "camera_movement": "",
      "lighting": "",
      "music_style": "",
      "transition": "",
      "voice_emotion": "",
      "character_reference": "",
      "video_style": "cinematic documentary",
      "aspect_ratio": "16:9",
      "negative_prompt": ""
    }}
  ]
}}
"""

# ==========================================
# GENERATE CONTENT
# ==========================================

response = None
used_model = None

start_time = time.time()

for model in MODELS:
    try:
        print(f"\nTrying model: {model}")

        response = client.models.generate_content(model=model, contents=prompt)

        used_model = model

        print(f"Success: {model}")

        break

    except Exception as e:
        print(f"Failed: {model}")
        print(e)

# ==========================================
# VERIFY RESPONSE
# ==========================================

if response is None:
    raise Exception("All available models failed.")

# ==========================================
# PARSE JSON
# ==========================================

raw_text = response.text.strip()

try:
    video_plan = json.loads(raw_text)

except json.JSONDecodeError:
    print("\nInvalid JSON returned by Gemini.")

    print("\n===== RAW RESPONSE =====\n")

    print(raw_text)

    raise

# ==========================================
# SAVE PROJECT FILES
# ==========================================

video_plan_file = project_dir / "video_plan.json"

with open(video_plan_file, "w", encoding="utf-8") as f:
    json.dump(video_plan, f, ensure_ascii=False, indent=2)

# ==========================================
# SAVE METADATA
# ==========================================

metadata = {
    "project_name": project_folder_name,
    "topic": topic,
    "model": used_model,
    "created_at": timestamp,
}

with open(project_dir / "project.json", "w", encoding="utf-8") as f:
    json.dump(metadata, f, ensure_ascii=False, indent=2)

# ==========================================
# SUMMARY
# ==========================================

elapsed = time.time() - start_time

print("\n=================================")
print("VIDEO PLAN CREATED")
print("=================================")

print(f"Title : {video_plan.get('title', 'Unknown')}")

print(f"Topic : {video_plan.get('topic', topic)}")

print(f"Scenes: {video_plan.get('total_scenes', 0)}")

print(f"Model : {used_model}")

print(f"Time  : {elapsed:.2f} seconds")

print(f"\nProject Folder:\n{project_dir}")

print(f"\nSaved:\n{video_plan_file}")
