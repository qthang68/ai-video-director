import os

from dotenv import load_dotenv
from google import genai

load_dotenv()

client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

try:
    # response = client.models.generate_content(
    #     model="gemini-3.8-flash", contents="hello"
    # )

    response = client.models.generate_content(
        model="models/gemini-omni-flash-preview", contents="hello"
    )

    print("✅ QUOTA OK")

    print(response.text)

except Exception as e:
    print("❌ FAILED")

    print(e)
