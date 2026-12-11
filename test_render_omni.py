import os
from pathlib import Path

from dotenv import load_dotenv
from google import genai

load_dotenv()

client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

prompt_file = (
    Path("projects")
    / "artificial_intelligence_20261209_135516"
    / "scenes"
    / "scene_001"
    / "prompt.txt"
)

with open(prompt_file, "r", encoding="utf-8") as f:
    prompt = f.read()

response = client.models.generate_content(
    model="gemini-omni-flash-preview", contents=prompt
)

print(response.text)
