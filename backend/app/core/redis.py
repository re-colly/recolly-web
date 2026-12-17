from typing import Any

from redis.asyncio import Redis

from app.core.config import get_settings
from app.core.metrics import increment

settings = get_settings()
_redis: Redis | None = None


def get_redis() -> Redis:
    global _redis
    if _redis is None:
        _redis = Redis.from_url(settings.redis_url, decode_responses=True)
    return _redis


async def close_redis() -> None:
    global _redis
    if _redis is not None:
        await _redis.aclose()
        _redis = None


async def enforce_rate_limit(key: str, limit: int, window_seconds: int) -> bool:
    """Return False when the caller exceeded the limit. Fail open on Redis errors."""
    try:
        redis = get_redis()
        count = await redis.incr(key)
        if count == 1:
            await redis.expire(key, window_seconds)
        if count > limit:
            increment("rate_limit_hits_total")
            return False
        return True
    except Exception:
        return True


async def cache_set(key: str, value: str, ttl_seconds: int) -> None:
    try:
        await get_redis().set(key, value, ex=ttl_seconds)
    except Exception:
        return


async def cache_get(key: str) -> Any:
    try:
        return await get_redis().get(key)
    except Exception:
        return None


async def cache_delete(key: str) -> None:
    try:
        await get_redis().delete(key)
    except Exception:
        return
