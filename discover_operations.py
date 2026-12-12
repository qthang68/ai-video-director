import inspect
import os

from dotenv import load_dotenv
from google import genai

load_dotenv()

client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

print(inspect.signature(client.operations.get))

print()

print(inspect.getdoc(client.operations.get))
