import os
import time

from google import genai

client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

print("Start request...")

t0 = time.time()

response = client.models.generate_content(model="gemini-3.8-flash", contents="hello")

t1 = time.time()

print(response.text)
print(f"Elapsed: {t1 - t0:.2f} seconds")
