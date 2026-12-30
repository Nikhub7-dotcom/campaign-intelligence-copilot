"""Opt-in paid-provider evaluation. Run inside the app container."""
import time
import agent
from db import initialize
from test_accuracy import CASES, compare_result

if not agent.model:
    raise SystemExit("GROQ_API_KEY required")
initialize()
passed = 0
for question, metric, group, month in CASES:
    result = {"mode": "error", "plan": None}
    time.sleep(8)
    try:
        result = agent.workflow.invoke({"question": question})
        if result.get("fallback_reason") == "RateLimitError":
            print("Throttled, retrying once after 60 seconds")
            time.sleep(60)
            result = agent.workflow.invoke({"question": question})
        assert result["mode"] == "Groq"
        assert result["plan"].intent == "analytics"
        compare_result(result, metric, group, month)
    except (AssertionError, ValueError, KeyError):
        print("FAIL", question, result["mode"], result.get("fallback_reason"), result["plan"])
    else:
        passed += 1
print(f"{passed}/{len(CASES)} passed with Groq planning")
raise SystemExit(int(passed != len(CASES)))