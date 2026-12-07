import asyncio
import logging
import time
from typing import Any, Awaitable, Callable

import orjson

from .config import REDIS_URL

log = logging.getLogger("trendaq.cache")

_store: dict[str, tuple[float, Any]] = {}
_inflight: dict[str, asyncio.Future] = {}
_redis_client = None
_redis_checked = False


async def get_redis():
    global _redis_client, _redis_checked
    if not _redis_checked and REDIS_URL:
        _redis_checked = True
        try:
            import redis.asyncio as aioredis
            client = aioredis.from_url(REDIS_URL, decode_responses=False, socket_timeout=2.0)
            await client.ping()
            _redis_client = client
            log.info("Redis cache connected at %s", REDIS_URL)
        except Exception as e:
            log.warning("Redis not reachable (%s); falling back to RAM cache", e)
            _redis_client = None
    return _redis_client


async def cached(key: str, ttl: float, fn: Callable[[], Awaitable[Any]], refresh: bool = False) -> Any:
    """Two-tier L1 (RAM) + L2 (Redis) TTL cache with single-flight locking."""
    # 1. Fast check L1 RAM
    hit = _store.get(key)
    if hit and not refresh and hit[0] > time.monotonic():
        return hit[1]

    # 2. Check L2 Redis
    r = await get_redis()
    if r and not refresh:
        try:
            raw = await r.get(key)
            if raw:
                val = orjson.loads(raw)
                pttl = await r.ttl(key)
                exp = time.monotonic() + (pttl if pttl and pttl > 0 else ttl)
                _store[key] = (exp, val)
                return val
        except Exception as e:
            log.debug("Redis get error for %s: %s", key, e)

    # 3. Single-flight execution
    if key in _inflight:
        return await asyncio.shield(_inflight[key])
    fut = asyncio.get_running_loop().create_future()
    _inflight[key] = fut
    try:
        value = await fn()
        # Save to L1 RAM
        _store[key] = (time.monotonic() + ttl, value)
        # Save to L2 Redis
        if r:
            try:
                serialized = orjson.dumps(value)
                await r.set(key, serialized, ex=max(1, int(ttl)))
                # If this is AI analysis, also save persistent last_good fallback
                if key.startswith("ai:"):
                    await r.set(f"last_good:{key}", serialized, ex=86400 * 3)
            except Exception as e:
                log.debug("Redis set error for %s: %s", key, e)
        fut.set_result(value)
        return value
    except BaseException as e:
        fut.set_exception(e)
        fut.exception()
        raise
    finally:
        _inflight.pop(key, None)


def peek(key: str) -> Any:
    hit = _store.get(key)
    return hit[1] if hit and hit[0] > time.monotonic() else None


def age(key: str, ttl: float) -> float | None:
    hit = _store.get(key)
    if not hit:
        return None
    return max(0.0, ttl - (hit[0] - time.monotonic()))


async def drop_async(prefix: str) -> None:
    # Drop L1 RAM
    for k in list(_store.keys()):
        if k.startswith(prefix):
            _store.pop(k, None)
    # Drop L2 Redis
    r = await get_redis()
    if r:
        try:
            keys = await r.keys(f"{prefix}*")
            if keys:
                await r.delete(*keys)
                log.info("Dropped %d keys from Redis matching '%s*'", len(keys), prefix)
        except Exception as e:
            log.debug("Redis drop error: %s", e)


def drop(prefix: str) -> None:
    # Instant synchronous drop from L1 RAM
    for k in list(_store.keys()):
        if k.startswith(prefix):
            _store.pop(k, None)
    # Fire asynchronous drop in Redis
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(drop_async(prefix))
    except RuntimeError:
        pass


async def get_last_good(key: str) -> dict | None:
    """Persistent fallback for one exact AI key (symbol + timeframe + target) if the AI is rate-limited."""
    r = await get_redis()
    if r:
        try:
            raw = await r.get(f"last_good:{key}")
            if raw:
                return orjson.loads(raw)
        except Exception as e:
            log.debug("Redis get_last_good error for %s: %s", key, e)
    return None
