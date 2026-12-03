"""Idempotency cache: Redis in compose, in-process dict when no cache is configured."""
from __future__ import annotations

import json
import os
import threading

_lock = threading.Lock()
_memory: dict[str, str] = {}
_redis_client = None


def get_cache():
    global _redis_client
    url = os.environ.get("REDIS_URL")
    if url:
        if _redis_client is None:
            import redis

            _redis_client = redis.Redis.from_url(url, decode_responses=True)
        return _RedisCache(_redis_client)
    return _MemoryCache()


class _MemoryCache:
    backend = "memory"

    def get(self, key: str):
        with _lock:
            raw = _memory.get(key)
        return json.loads(raw) if raw is not None else None

    def set(self, key: str, value, ttl_sec: int = 86400) -> None:
        with _lock:
            _memory[key] = json.dumps(value)

    def backend_info(self) -> dict:
        return {"backend": self.backend, "keys": len(_memory)}


class _RedisCache:
    backend = "redis"

    def __init__(self, client) -> None:
        self.client = client

    def get(self, key: str):
        raw = self.client.get(key)
        return json.loads(raw) if raw else None

    def set(self, key: str, value, ttl_sec: int = 86400) -> None:
        self.client.set(key, json.dumps(value), ex=ttl_sec)

    def backend_info(self) -> dict:
        return {"backend": self.backend, "keys": int(self.client.dbsize())}
