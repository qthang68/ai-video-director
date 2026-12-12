import inspect
import os

from dotenv import load_dotenv
from google import genai

load_dotenv()

client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

print("\nGENERATE VIDEOS METHOD\n")

print(inspect.signature(client.models.generate_videos))

print("\nDOCSTRING\n")

print(inspect.getdoc(client.models.generate_videos))
