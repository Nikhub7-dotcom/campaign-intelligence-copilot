import os
import re
from pathlib import Path
from typing import Literal, TypedDict

from langchain_core.documents import Document
from langchain_groq import ChatGroq
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict
from rank_bm25 import BM25Okapi

from budget import BudgetExceeded, reserve
from db import months, metrics, report


class Intent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent: Literal["analytics", "strategy", "hybrid"]
    metric: Literal["ctr", "cpm", "cpc", "roas", "spend", "revenue"]
    group: Literal["ad_group", "month"]


class Plan(Intent):
    month: Literal["July", "August", "September", "October", "November"] | None = None


class State(TypedDict, total=False):
    question: str
    visitor: str
    use_ai: bool
    retry_after: int
    plan: Plan
    mode: str
    data: dict
    sources: list
    answer: str
    recommendation_mode: str
    fallback_reason: str


def tokens(s):
    return re.findall(r"[a-z]+", s.lower())


docs = []
for line in Path(__file__).with_name("strategy.md").read_text(encoding="utf-8").splitlines():
    topic, title, url, body = line.split(" | ")
    docs.append(Document(page_content=topic + " | " + body,
                         metadata={"source": title, "url": url, "topic": topic.lower()}))
index = BM25Okapi([tokens(d.page_content) for d in docs])
model = None
if os.getenv("GROQ_API_KEY"):
    model = ChatGroq(model=os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"),
                     temperature=0, reasoning_effort="low", max_tokens=600, timeout=12, max_retries=0)


def local(q):
    q = q.lower().replace("cost per thousand impressions", "cpm")
    aliases = {"click through rate": "ctr", "cost per click": "cpc",
               "cost per thousand": "cpm", "return on ad spend": "roas"}
    for phrase, key in aliases.items():
        q = q.replace("-", " ").replace(phrase, key)
    found = [m for m in metrics if m in tokens(q)]
    if len(found) != 1:
        raise ValueError("Ask for one metric per question — CTR, CPC, CPM, ROAS, spend or revenue.")
    group = "month" if re.search("monthly|trend|by month|over time|which month|each month|per month|across months", q) else "ad_group"
    names = [n for n in months if n.lower() in tokens(q)]
    if len(names) > 1:
        raise ValueError("Choose one month or compare all months.")
    intent = "analytics"
    if re.search("recommend|improve|optimi|why|scale|advice|strategy|should", q):
        intent = "hybrid"
    if re.search(r"define|meaning|formula|what does|^what is \w+\??$|how to ", q):
        intent = "strategy"
    return Plan(intent=intent, metric=found[0], group=group,
                month=names[0] if names else None)


def classify(s):
    if re.search(r"\b(daily|days?|weeks?|weekly|channel[s]?|yesterday|today|last month|january|february|march|april|may|june|december|20(?!21)\d\d)\b", s["question"], re.I):
        raise ValueError("Only monthly paid search data from July to November 2021 is available.")
    if re.search(r"\b(conversions?|cpa|profit|roi|customers?|facebook|tiktok|instagram|meta|yoy|forecast)\b", s["question"], re.I):
        raise ValueError("This report supports paid search CTR, CPC, CPM, ROAS, spend and revenue only.")
    if len(set(tokens(s["question"])).intersection(metrics)) > 1:
        raise ValueError("Ask for one metric at a time.")
    named = [name for name in months if name.lower() in tokens(s["question"])]
    if len(named) > 1:
        raise ValueError("Choose one month or compare all months.")
    reason = ""
    if model and s.get("use_ai", True):
        reserve(s.get("visitor", "cli"))
        try:
            plan = model.with_structured_output(Intent, method="json_schema", strict=True).invoke([
                ("system", "Plan one advertising report. Use strategy for definitions, hybrid "
                 "for recommendations using numbers, analytics for results. Default to "
                 "all months by ad_group. Use group month only for trends or comparisons across months. "
                 "For a single named month use group ad_group as the grouping. "
                 "Never output SQL."),
                ("human", s["question"])])
            plan = Plan(**Intent.model_validate(plan).model_dump(), month=named[0] if named else None)
            if re.search(r"\b(recommend|improve|should|advice|optimize)\b", s["question"], re.I):
                plan.intent = "hybrid"
            if plan.month:
                plan.group = "ad_group"
            return {"plan": plan, "mode": "Groq"}
        except Exception as exc:
            reason = type(exc).__name__
    return {"plan": local(s["question"]), "fallback_reason": reason, "mode": "Rules fallback" if reason else "Rules"}


def retrieve(s):
    p = s["plan"]
    scores = index.get_scores(tokens(s["question"]) + [p.metric] * 4)
    candidates = [i for i, doc in enumerate(docs)
                  if doc.metadata["topic"] in {p.metric, "experiment", "targeting"}]
    primary = next(i for i in candidates if docs[i].metadata["topic"] == p.metric)
    selected = [primary]
    if p.intent == "hybrid":
        selected.append(max((i for i in candidates if i != primary), key=lambda i: scores[i]))
    return {"sources": [{**docs[i].metadata, "text": docs[i].page_content} for i in selected]}


def analyze(s):
    p = s["plan"]
    rows = s.get("data", {}).get("rows", [])
    evidence = " ".join(d["text"].split("| ")[-1] for d in s.get("sources", []))
    result = ""
    if rows:
        unit = {"ctr": "%", "roas": "×"}.get(p.metric, "")
        def describe(r):
            return f"{r['label']} ({r['value']:,.2f}{unit})"
        result = f"{p.metric.upper()} "
        if len(rows) == 1:
            result += f"was {describe(rows[0])}."
        elif p.group == "month":
            high = max(rows, key=lambda r: r["value"])
            low = min(rows, key=lambda r: r["value"])
            result += f"peaked in {describe(high)} and was lowest in {describe(low)}."
        else:
            result += f"for {describe(rows[0])}"
            if len(rows) > 1:
                result += f" ranks first, compared with {describe(rows[-1])} at the other end"
            result += "."
    elif "data" in s:
        result = "No measurable results for that selection."
    if s["mode"] == "Groq" and evidence and rows:
        try:
            reserve(s.get("visitor", "cli"))
            advice = model.invoke([
                ("system", "Write one specific next experiment based only on this measured "
                 "summary and playbook. One short sentence without digits, dates, numbers or percentages. Do not claim causality."),
                ("human", result + " " + evidence)]).content
            if isinstance(advice, str) and advice.strip() and not re.search(r"\d", advice):
                return {"answer": result + " " + advice, "recommendation_mode": "Groq"}
        except BudgetExceeded as exc:
            return {"answer": result + " " + evidence, "retry_after": exc.seconds}
        except Exception:
            pass
    return {"answer": (result + " " + evidence).strip()}


graph = StateGraph(State)
graph.add_node("classify", classify)
graph.add_node("query", lambda s: {"data": report(s["plan"])})
graph.add_node("retrieve", retrieve)
graph.add_node("analyze", analyze)
graph.add_edge(START, "classify")
graph.add_conditional_edges("classify", lambda s: "retrieve" if s["plan"].intent == "strategy" else "query")
graph.add_conditional_edges("query", lambda s: "retrieve" if s["plan"].intent == "hybrid" else "analyze")
graph.add_edge("retrieve", "analyze")
graph.add_edge("analyze", END)
workflow = graph.compile()