import json
import os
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
# OUTPUT
# ==========================================

output_dir = Path("debug")

output_dir.mkdir(parents=True, exist_ok=True)

# ==========================================
# FIND OMNI MODELS
# ==========================================

omni_models = []

print("\n=================================")
print("DISCOVER OMNI API")
print("=================================\n")

for model in client.models.list():
    model_name = getattr(model, "name", "")

    if "omni" in model_name.lower():
        omni_models.append(model)

        print(model_name)

# ==========================================
# SAVE MODEL INFO
# ==========================================

for model in omni_models:
    model_name = getattr(model, "name", "unknown")

    safe_name = model_name.replace("/", "_").replace(":", "_")

    result = {"name": model_name, "raw": str(model)}

    # dump all readable attributes
    try:
        attrs = {}

        for attr in dir(model):
            if attr.startswith("_"):
                continue

            try:
                value = getattr(model, attr)

                if callable(value):
                    continue

                attrs[attr] = str(value)

            except Exception:
                pass

        result["attributes"] = attrs

    except Exception as e:
        result["attribute_error"] = str(e)

    output_file = output_dir / f"{safe_name}.json"

    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print(f"\nSaved:\n{output_file}")

# ==========================================
# TEST GET MODEL
# ==========================================

print("\n=================================")
print("MODEL LOOKUP TEST")
print("=================================")

try:
    model = client.models.get("models/gemini-omni-flash-preview")

    output_file = output_dir / "omni_get_model.json"

    with open(output_file, "w", encoding="utf-8") as f:
        json.dump({"raw": str(model)}, f, ensure_ascii=False, indent=2)

    print(f"\nSaved:\n{output_file}")

except Exception as e:
    print(f"\nget() failed:\n{e}")

print("\nDone.")
