"""Compare SQL outputs to an independent aggregation of the original CSV."""
import csv
from collections import defaultdict

import pytest

import agent
from db import initialize

CASES = [
    ("Which month had the highest ROAS?", "roas", "month", None),
    ("Average cost per click by month", "cpc", "month", None),
    ("CTR trend", "ctr", "month", None),
    ("Show CPM over time", "cpm", "month", None),
    ("Revenue each month", "revenue", "month", None),
    ("Spend across months", "spend", "month", None),
    ("Compare click-through rate in October", "ctr", "ad_group", "October"),
    ("Show revenue for July", "revenue", "ad_group", "July"),
    ("Return on ad spend in August", "roas", "ad_group", "August"),
    ("Cost per thousand impressions in November", "cpm", "ad_group", "November"),
    ("CPC for September", "cpc", "ad_group", "September"),
    ("Compare spend by ad group", "spend", "ad_group", None),
]


@pytest.fixture(scope="module", autouse=True)
def setup_data():
    initialize()


@pytest.mark.parametrize("question,metric,group,month", CASES)
def test_question(monkeypatch, question, metric, group, month):
    monkeypatch.setattr(agent, "model", None)
    actual = agent.workflow.invoke({"question": question})
    compare_result(actual, metric, group, month)


def compare_result(actual, metric, group, month):
    expected = defaultdict(lambda: [0, 0, 0, 0])
    with open("final_shop_6modata.csv", newline="") as source:
        for record in csv.DictReader(source):
            if month and record["Month"] != month:
                continue
            key = record["Month" if group == "month" else "Ad Group"]
            for i, col in enumerate(["Impressions", "Clicks", "Cost", "Revenue"]):
                expected[key][i] += int(record[col])
    values = {}
    for label, (views, clicks, cost, revenue) in expected.items():
        value = dict(ctr=100*clicks/views, cpc=cost/clicks, cpm=1000*cost/views,
                     roas=revenue/cost, spend=cost, revenue=revenue)[metric]
        values[label] = round(value, 2)
    assert {r["label"]: r["value"] for r in actual["data"]["rows"]} == values