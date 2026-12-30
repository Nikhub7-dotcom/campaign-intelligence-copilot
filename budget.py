"""Reserve a model call before inference, shared by all workers using this DB."""
import hashlib
import math
import os
import time
import secrets
from functools import lru_cache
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
    if os.getenv("RENDER"):
        # Render terminates public requests at Cloudflare before its load balancer.
        chain = request.headers.get("x-forwarded-for", address).split(",")
        address = request.headers.get("cf-connecting-ip") or chain[-2 if len(chain) > 1 else -1]
        address = address.strip()
    try:
        address = str(ip_address(address))
    except ValueError:
        address = "unknown"
    return hashlib.sha256(address.encode()).hexdigest()


# The whole check and reservation runs atomically on the private quota store.
_SCRIPT = """
local t = redis.call('TIME')
local now = tonumber(t[1]) + tonumber(t[2])/1000000
local limits = {100, 4, 4}
local windows = {86400, 60, 60}
for i, key in ipairs(KEYS) do
    redis.call('ZREMRANGEBYSCORE', key, '-inf', now - windows[i])
    if redis.call('ZCARD', key) >= limits[i] then
        local earliest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
        return math.max(1, math.ceil(tonumber(earliest[2]) + windows[i] - now))
    end
end
for i, key in ipairs(KEYS) do
    redis.call('ZADD', key, now, ARGV[1])
    redis.call('EXPIRE', key, windows[i] + 1)
end
return 0
"""


@lru_cache
def quota_store():
    from redis import Redis
    return Redis.from_url(os.environ["QUOTA_URL"], socket_timeout=3, socket_connect_timeout=3)


def reserve(visitor, now=None):
    if os.getenv("QUOTA_URL"):
        from redis.exceptions import RedisError
        try:
            ip, _, session = visitor.partition(":")
            delay = quota_store().eval(_SCRIPT, 3, "campaign:all", "campaign:ip:" + ip,
                                       "campaign:session:" + (session or ip), secrets.token_hex(16))
        except RedisError as exc:
            # Keep standard reports available without allowing unmetered requests.
            raise BudgetExceeded(60) from exc
        if delay:
            raise BudgetExceeded(delay)
        return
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