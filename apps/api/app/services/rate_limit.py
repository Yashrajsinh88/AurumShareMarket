from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Literal

from redis.asyncio import Redis


@dataclass(slots=True)
class _LocalWindow:
    count: int
    resets_at: float


@dataclass(frozen=True, slots=True)
class RateLimitResult:
    allowed: bool
    limit: int
    remaining: int
    retry_after_seconds: int
    backend: Literal["redis", "local"]


class RateLimiter:
    def __init__(self, redis: Redis | None, *, local_capacity: int = 10_000) -> None:
        self._redis = redis
        self._redis_healthy = redis is not None
        self._local_capacity = local_capacity
        self._local: dict[str, _LocalWindow] = {}
        self._lock = asyncio.Lock()

    async def allow(self, key: str, limit: int, window_seconds: int) -> bool:
        return (await self.check(key, limit, window_seconds)).allowed

    async def check(self, key: str, limit: int, window_seconds: int) -> RateLimitResult:
        if self._redis is not None:
            try:
                redis_key = f"rate-limit:{key}:{int(time.time() // window_seconds)}"
                count = await self._redis.incr(redis_key)
                if count == 1:
                    await self._redis.expire(redis_key, window_seconds + 1)
                ttl = await self._redis.ttl(redis_key)
                self._redis_healthy = True
                return RateLimitResult(
                    allowed=bool(count <= limit),
                    limit=limit,
                    remaining=max(0, limit - int(count)),
                    retry_after_seconds=max(1, int(ttl) if ttl and ttl > 0 else window_seconds),
                    backend="redis",
                )
            except Exception:
                self._redis_healthy = False
        return await self._check_local(key, limit, window_seconds)

    async def _check_local(self, key: str, limit: int, window_seconds: int) -> RateLimitResult:
        now = time.monotonic()
        async with self._lock:
            window = self._local.get(key)
            if window is None or window.resets_at <= now:
                self._purge_expired(now)
                if key not in self._local and len(self._local) >= self._local_capacity:
                    return RateLimitResult(
                        allowed=False,
                        limit=limit,
                        remaining=0,
                        retry_after_seconds=window_seconds,
                        backend="local",
                    )
                self._local[key] = _LocalWindow(count=1, resets_at=now + window_seconds)
                count = 1
                resets_at = now + window_seconds
            else:
                window.count += 1
                count = window.count
                resets_at = window.resets_at
            return RateLimitResult(
                allowed=count <= limit,
                limit=limit,
                remaining=max(0, limit - count),
                retry_after_seconds=max(1, int(resets_at - now + 0.999)),
                backend="local",
            )

    def _purge_expired(self, now: float) -> None:
        expired = [key for key, window in self._local.items() if window.resets_at <= now]
        for key in expired:
            self._local.pop(key, None)

    @property
    def backend(self) -> Literal["redis", "local"]:
        return "redis" if self._redis_healthy else "local"
