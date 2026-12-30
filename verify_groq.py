"""Explicit, opt-in smoke test for a configured Groq account."""
import os
import httpx

if not os.getenv("GROQ_API_KEY") or not os.getenv("APP_TOKEN"):
    raise SystemExit("Set GROQ_API_KEY and APP_TOKEN and recreate the web service.")

response = httpx.post(
    "http://127.0.0.1:8000/ask",
    headers={"Authorization": "Bearer " + os.environ["APP_TOKEN"]},
    json={"question": "Which month had the highest ROAS?"},
    timeout=40,
)
response.raise_for_status()
result = response.json()
if result["mode"] != "Groq":
    raise SystemExit("Groq planning unavailable. Check credentials, model and quota.")
if result["plan"]["group"] != "month" or "October (1.01" not in result["answer"]:
    raise SystemExit("The model did not return the expected monthly ROAS report.")
print("Verified Groq planning and the October ROAS result.")
