from __future__ import annotations

from uuid import UUID

from app.core.redis import get_redis


async def allow_request(key_id: UUID, *, capacity: int = 60, window_seconds: int = 60) -> bool:
    """A coarse per-key budget. Provider 429s still trigger retry and fallback."""
    try:
        redis = get_redis()
        key = f"provider_budget:{key_id}"
        count = await redis.incr(key)
        if count == 1:
            await redis.expire(key, window_seconds)
        return count <= capacity
    except Exception:
        return True
