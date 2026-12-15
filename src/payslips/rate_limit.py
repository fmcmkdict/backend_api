"""Small Redis counters for payslip downloads and email resends.

If Redis cannot be reached the check fails open and the request continues.
A salary download is still authenticated; the limit only slows repeated calls.
"""

from __future__ import annotations

import logging

import redis.asyncio as redis
from fastapi import HTTPException, status

from src.core.config import settings

logger = logging.getLogger(__name__)


async def enforce_rate_limit(bucket: str, user_id: int, limit: int, window_seconds: int) -> None:
    if limit <= 0:
        return
    key = f"payslip:{bucket}:{user_id}"
    try:
        client = redis.from_url(settings.redis_url, decode_responses=True)
        try:
            count = await client.incr(key)
            if count == 1:
                await client.expire(key, window_seconds)
            if int(count) > limit:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many requests. Try again later.",
                )
        finally:
            await client.aclose()
    except HTTPException:
        raise
    except Exception:
        logger.warning("Payslip rate limit skipped because Redis is unavailable", exc_info=True)
