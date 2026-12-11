"""Redis caching, rate-limiting, daily quota, and request alternatives storage."""

from datetime import datetime, timezone
import json
from typing import Any

from redis.asyncio import Redis


class RedisService:
    """Async Redis helper wrapping rate limits, quotas, and transient caches."""

    def __init__(self, redis: Redis) -> None:
        self.redis = redis

    @classmethod
    def from_url(cls, redis_url: str) -> "RedisService":
        client = Redis.from_url(redis_url, decode_responses=True)
        return cls(client)

    async def close(self) -> None:
        await self.redis.aclose()

    async def ping(self) -> bool:
        try:
            return bool(await self.redis.ping())
        except Exception:
            return False

    async def check_rate_limit(self, key: str, max_requests: int, window_seconds: int = 60) -> bool:
        """Sliding/fixed window rate limiter. Returns True if allowed, False if exceeded."""
        redis_key = f"rl:{key}"
        count = await self.redis.incr(redis_key)
        if count == 1:
            await self.redis.expire(redis_key, window_seconds)
        return count <= max_requests

    async def check_and_increment_daily_quota(self, user_id: int, daily_limit: int) -> tuple[bool, int]:
        """Atomically check and increment user's daily quota. Returns (allowed, remaining)."""
        if daily_limit <= 0:
            return True, 999999
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        key = f"quota:{user_id}:{today}"
        used = await self.redis.incr(key)
        if used == 1:
            await self.redis.expire(key, 172800)  # 48 hours
        if used > daily_limit:
            return False, 0
        return True, max(0, daily_limit - used)

    async def get_daily_used(self, user_id: int) -> int:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        val = await self.redis.get(f"quota:{user_id}:{today}")
        return int(val) if val else 0

    async def get_url_cache(self, url_hash: str) -> dict[str, Any] | None:
        raw = await self.redis.get(f"urlcache:{url_hash}")
        if not raw:
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return None

    async def set_url_cache(
        self,
        url_hash: str,
        payload: dict[str, Any],
        ttl_seconds: int = 86400 * 7,
    ) -> None:
        await self.redis.set(f"urlcache:{url_hash}", json.dumps(payload), ex=ttl_seconds)

    async def delete_url_cache(self, url_hash: str) -> None:
        await self.redis.delete(f"urlcache:{url_hash}")

    async def set_alternatives(
        self,
        request_id: int,
        alternatives: list[dict[str, Any]],
        ttl_seconds: int = 86400,
    ) -> None:
        await self.redis.set(f"alts:{request_id}", json.dumps(alternatives), ex=ttl_seconds)

    async def get_alternatives(self, request_id: int) -> list[dict[str, Any]]:
        raw = await self.redis.get(f"alts:{request_id}")
        if not raw:
            return []
        try:
            data = json.loads(raw)
            return data if isinstance(data, list) else []
        except json.JSONDecodeError:
            return []

    async def set_search_results(
        self,
        request_id: int,
        track_ids: list[int],
        ttl_seconds: int = 86400,
    ) -> None:
        await self.redis.set(f"search_res:{request_id}", json.dumps(track_ids), ex=ttl_seconds)

    async def get_search_results(self, request_id: int) -> list[int]:
        raw = await self.redis.get(f"search_res:{request_id}")
        if not raw:
            return []
        try:
            data = json.loads(raw)
            return [int(x) for x in data] if isinstance(data, list) else []
        except (json.JSONDecodeError, ValueError, TypeError):
            return []
