"""Cache only successful JSON payloads. Redis is optional on the request path."""

import json
import os
from functools import lru_cache
from hashlib import sha256

from prometheus_client import Counter
from redis import Redis, RedisError
from redis.backoff import NoBackoff
from redis.retry import Retry

events = Counter("matinee_cache", "Cache lookups", ["family", "result"])


@lru_cache
def connect(url: str):
    return Redis.from_url(
        url,
        decode_responses=True,
        socket_connect_timeout=0.25,
        socket_timeout=0.35,
        retry=Retry(NoBackoff(), 0),
    )


def client():
    url = os.getenv("REDIS_URL")
    return connect(url) if url else None


def key(family: str, *parts) -> str:
    digest = sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()
    return f"matinee:v2:{family}:{digest}"


def read(name: str):
    family = name.split(":")[2]
    try:
        store = client()
        if store is None:
            events.labels(family, "disabled").inc()
            return None
        value = store.get(name)
        parsed = json.loads(value) if value else None
        events.labels(family, "hit" if parsed is not None else "miss").inc()
        return parsed
    except (RedisError, ValueError, OSError):
        events.labels(family, "unavailable").inc()
        return None


def write(name: str, value, ttl: int):
    try:
        store = client()
        if store is not None:
            store.setex(name, ttl, json.dumps(value))
    except (RedisError, ValueError, OSError):
        events.labels(name.split(":")[2], "write_error").inc()
