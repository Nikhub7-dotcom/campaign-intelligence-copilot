import os
import csv
import hashlib
from pathlib import Path

import sqlalchemy as sa

url = os.getenv("DATABASE_URL", "sqlite:///paid_search.db")
for prefix in ("postgres://", "postgresql://"):
    if url.startswith(prefix):
        url = "postgresql+psycopg://" + url[len(prefix):]
engine = sa.create_engine(url, pool_pre_ping=True)
meta = sa.MetaData()
months = ["July", "August", "September", "October", "November"]
ads = sa.Table(
    "paid_search_2021_v1", meta,
    sa.Column("month", sa.Integer, primary_key=True),
    sa.Column("ad_group", sa.String, primary_key=True),
    *(sa.Column(k, sa.Integer, nullable=False)
      for k in ("impressions", "clicks", "spend", "revenue")),
)


def initialize():
    path = Path(__file__).with_name("final_shop_6modata.csv")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != "e84bc05242b43fd4a0efaa0176a99eae291c97f672e12ecb4b28fa9a7c1f61e5":
        raise ValueError("Unexpected Kaggle CSV checksum")
    with path.open(newline="") as f:
        rows = [dict(month=months.index(r["Month"]) + 7, ad_group=r["Ad Group"],
                     impressions=int(r["Impressions"]), clicks=int(r["Clicks"]),
                     spend=int(r["Cost"]), revenue=int(r["Revenue"]))
                for r in csv.DictReader(f)]
    with engine.begin() as conn:
        if engine.dialect.name == "postgresql":
            conn.execute(sa.text("SELECT pg_advisory_xact_lock(71823)"))
        meta.create_all(conn)
        if not conn.scalar(sa.select(sa.func.count()).select_from(ads)):
            conn.execute(ads.insert(), rows)
        if sorted(conn.execute(sa.select(ads))) != sorted(tuple(r.values()) for r in rows):
            raise ValueError("Database does not match Kaggle snapshot")


def ratio(a, b, scale=1):
    return scale * sa.func.sum(a) / sa.func.nullif(sa.func.sum(b), 0)


c = ads.c
metrics = {
    "ctr": ratio(c.clicks, c.impressions, 100),
    "cpc": ratio(c.spend, c.clicks),
    "cpm": ratio(c.spend, c.impressions, 1000),
    "roas": ratio(c.revenue, c.spend),
    "spend": sa.func.sum(c.spend),
    "revenue": sa.func.sum(c.revenue),
}


def report(plan):
    group = {"ad_group": c.ad_group, "month": c.month}[plan.group]
    value = metrics[plan.metric].label("value")
    with engine.begin() as conn:
        if engine.dialect.name == "postgresql":
            conn.execute(sa.text("SET TRANSACTION READ ONLY"))
            conn.execute(sa.text("SET LOCAL statement_timeout = '3s'"))
        stmt = sa.select(group.label("label"), value)
        if plan.month:
            stmt = stmt.where(c.month == months.index(plan.month) + 7)
        order = value.asc() if plan.metric in ("cpc", "cpm") else value.desc()
        stmt = stmt.group_by(group).order_by(group if plan.group == "month" else order.nulls_last()).limit(90)
        if not stmt.is_select or stmt.get_final_froms() != [ads]:
            raise ValueError("Invalid report")
        rows = [{"label": months[k-7] if plan.group == "month" else k, "value": round(float(v), 2)}
                for k, v in conn.execute(stmt) if v is not None]
        return dict(rows=rows, start=plan.month or "July", end=plan.month or "November",
                    sql=str(stmt.compile(engine, compile_kwargs={"literal_binds": True})))