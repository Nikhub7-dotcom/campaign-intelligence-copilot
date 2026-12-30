from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

import agent
import budget
from main import app


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    monkeypatch.delenv("QUOTA_URL", raising=False)
    db = create_engine("sqlite:///" + str(tmp_path / "quota.db"))
    budget.calls.create(db)
    monkeypatch.setattr(budget, "engine", db)
    yield db
    db.dispose()


def test_limits(ledger):
    for i in range(4):
        budget.reserve("first", now=100)
    with pytest.raises(budget.BudgetExceeded) as exc:
        budget.reserve("first", now=101)
    assert exc.value.seconds == 59
    budget.reserve("first", now=160)
    for i in range(95):
        budget.reserve(str(i), now=161)
    with pytest.raises(budget.BudgetExceeded) as exc:
        budget.reserve("another", now=162)
    assert exc.value.seconds == 86400 - 62
    budget.reserve("another", now=86500)


def test_concurrent(ledger):
    def attempt(_):
        try:
            budget.reserve("one", now=1234)
            return 1
        except budget.BudgetExceeded:
            return 0
    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(attempt, range(12))) == 4


def test_hybrid_and_fallback(ledger, monkeypatch):
    class Planner:
        def with_structured_output(self, *args, **kwargs):
            return SimpleNamespace(invoke=lambda _: agent.Intent(
                metric="roas", group="month", intent="hybrid"))

        def invoke(self, messages):
            return SimpleNamespace(content="Review margins first.")

    monkeypatch.setattr(agent, "model", Planner())
    monkeypatch.delenv("APP_TOKEN", raising=False)
    monkeypatch.setenv("PUBLIC_DEMO", "1")
    with TestClient(app) as client:
        payload = {"question": "How should I improve monthly ROAS?"}
        for _ in range(2):
            result = client.post("/ask", json=payload).json()
            assert result["recommendation_mode"] == "Groq"
            assert "visitor" not in result
        response = client.post("/ask", json=payload)
        assert response.status_code == 429
        assert int(response.headers["Retry-After"]) > 0
        result = client.post("/ask", json={**payload, "use_ai": False}).json()
        assert result["mode"] == "Rules"
        assert len(result["data"]["rows"]) == 5


def test_render_ingress(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    request = SimpleNamespace(client=None, headers={
        "cf-connecting-ip": "192.0.2.1", "x-forwarded-for": "192.0.2.1, 192.0.2.2"})
    before = budget.visitor_id(request)
    request.headers["x-forwarded-for"] = "192.0.2.1, 192.0.2.3"
    assert budget.visitor_id(request) == before
    request.headers["cf-connecting-ip"] = "192.0.2.4"
    assert budget.visitor_id(request) != before
