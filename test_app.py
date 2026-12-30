import pytest
from fastapi.testclient import TestClient
from main import app
from db import c, ads, engine
import sqlalchemy as sa


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("APP_TOKEN", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr("agent.model", None)
    with TestClient(app) as api:
        yield api


def ask(client, question):
    return client.post("/ask", json={"question": question})


@pytest.mark.parametrize("metric", ["CTR", "CPC", "CPM", "ROAS", "spend", "revenue"])
def test_report(client, metric):
    body = ask(client, f"Compare {metric} by month").json()
    assert len(body["data"]["rows"]) == 5
    assert body["plan"]["month"] is None
    assert body["data"]["sql"].startswith("SELECT")
    assert "sources" not in body


def test_routes(client):
    result = ask(client, "Define CTR").json()
    assert "data" not in result and "CTR" in result["sources"][0]["text"]
    hybrid = ask(client, "How should I improve ROAS in November?").json()
    assert len(hybrid["data"]["rows"]) == 39
    assert "ROAS" in hybrid["sources"][0]["text"]
    assert len(ask(client, "CPC trend").json()["data"]["rows"]) == 5


def test_bounds(client, monkeypatch):
    assert ask(client, "CTR for 100 days").status_code == 422
    assert ask(client, "DROP TABLE demo_performance").status_code == 422
    assert "DROP" not in ask(client, "CTR; DROP TABLE demo_performance").json()["data"]["sql"]
    monkeypatch.setenv("APP_TOKEN", "test")
    assert ask(client, "CTR").status_code == 401


def test_weighted_ctr(client):
    result = ask(client, "CTR by month").json()
    with engine.connect() as conn:
        totals = conn.execute(sa.select(*(sa.func.sum(k) for k in
            [c.clicks, c.impressions, c.spend, c.revenue]))).one()
        assert tuple(totals) == (924503, 2674699, 635372, 561960)
        july = conn.execute(sa.select(sa.func.sum(c.clicks),
            sa.func.sum(c.impressions)).where(c.month == 7)).one()
    assert result["data"]["rows"][0]["value"] == round(100 * july[0] / july[1], 2)


@pytest.mark.parametrize("query", ["Compare CPC and CTR", "Show profit", "Facebook CTR",
                                   "Daily ROAS", "Compare July and August revenue"])
def test_scope(client, query):
    assert ask(client, query).status_code == 422


def test_sources(client):
    body = ask(client, "How should I improve ROAS?").json()
    assert len(body["sources"]) == 2
    assert body["sources"][0]["url"].startswith("https://support.google.com/")
