from __future__ import annotations

import time
from collections import defaultdict, deque
from typing import Deque, Dict, Tuple

from fastapi import HTTPException, status


class SlidingWindowLimiter:
    """Simple per-user sliding-window rate limiter to protect LLM and discovery quotas."""

    def __init__(self) -> None:
        self._buckets: Dict[Tuple[str, str], Deque[float]] = defaultdict(deque)

    def check(self, user_id: str, bucket: str, limit: int, window_seconds: int = 3600) -> None:
        now = time.monotonic()
        key = (user_id, bucket)
        q = self._buckets[key]
        cutoff = now - window_seconds
        while q and q[0] < cutoff:
            q.popleft()
        if len(q) >= limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Rate limit exceeded for {bucket} ({limit} per {window_seconds}s). Please wait before retrying.",
            )
        q.append(now)


rate_limiter = SlidingWindowLimiter()
