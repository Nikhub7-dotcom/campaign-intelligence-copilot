"""Reserve a model call before inference, shared by all workers using this DB."""
import hashlib
import math
import os
import time
from ipaddress import ip_address

import sqlalchemy as sa

from db import engine, meta

calls = sa.Table("model_usage", meta,
                 sa.Column("id", sa.Integer, primary_key=True),
                 sa.Column("visitor", sa.String(64), nullable=False),
                 sa.Column("stamp", sa.Float, nullable=False))


class BudgetExceeded(Exception):
    def __init__(self, seconds):
        self.seconds = max(1, math.ceil(seconds))


def visitor_id(request):
    address = request.client.host if request.client else "unknown"
    # Only use a forwarded address behind the configured ingress.
    if (os.getenv("SPACE_ID") or os.getenv("RENDER")) and request.headers.get("x-forwarded-for"):
        address = request.headers["x-forwarded-for"].split(",")[-1].strip()
    try:
        address = str(ip_address(address))
    except ValueError:
        address = "unknown"
    return hashlib.sha256(address.encode()).hexdigest()


def reserve(visitor, now=None):
    with engine.begin() as db:
        if engine.dialect.name == "postgresql":
            db.execute(sa.text("SELECT pg_advisory_xact_lock(71824)"))
        else:
            db.exec_driver_sql("BEGIN IMMEDIATE")
        now = time.time() if now is None else now
        db.execute(calls.delete().where(calls.c.stamp <= now - 86400))
        recent = db.execute(sa.select(calls.c.visitor, calls.c.stamp)
                            .order_by(calls.c.stamp)).all()
        if len(recent) >= 100:
            raise BudgetExceeded(recent[0].stamp + 86400 - now)
        mine = [r.stamp for r in recent if r.visitor == visitor and r.stamp > now - 60]
        if len(mine) >= 4:
            raise BudgetExceeded(mine[0] + 60 - now)
        db.execute(calls.insert().values(visitor=visitor, stamp=now))