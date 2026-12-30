"""Export only public, reproducible reports. Never contact a model during a build."""
import json
import os
from pathlib import Path

os.environ.pop("GROQ_API_KEY", None)
from agent import workflow
from db import initialize, months, metrics

initialize()
questions = ["Which month had the highest ROAS and what should I test next?",
             "CTR by ad group in October", "Monthly CPC", "How should I improve CPM?", "Define ROAS"]
for metric in metrics:
    questions.extend([f"Monthly {metric.upper()}", f"Define {metric.upper()}",
                      f"Compare {metric.upper()} by ad group"])
    questions.extend(f"{metric} by ad group in {m}" for m in months)

reports = {}
for question in dict.fromkeys(questions):
    result = workflow.invoke({"question": question})
    result["plan"] = result["plan"].model_dump()
    result["mode"] = "Saved report"
    reports[question] = result

payload = json.dumps(reports, ensure_ascii=False).replace("<", r"\u003c")
html = Path("index.html").read_text(encoding="utf-8")
out = Path("dist")
out.mkdir(exist_ok=True)
(out / "index.html").write_text(html.replace("<script>", "<script>window.previewReports=" +
                                              payload + ";\n"), encoding="utf-8")
print(len(reports), "reports")
