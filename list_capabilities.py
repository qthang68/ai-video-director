import os

from dotenv import load_dotenv
from google import genai

load_dotenv()

print("API =", os.getenv("GEMINI_API_KEY"))

client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

for model in client.models.list():
    if "omni" in model.name.lower():
        print(model.name)

    if "video" in model.name.lower():
        print(model.name)

    if "veo" in model.name.lower():
        print(model.name)
