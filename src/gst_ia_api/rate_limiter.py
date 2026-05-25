"""Per-tenant sliding-window rate limiter backed by Redis.

Three plans (PRD Section 16):
  starter       — 60  requests / minute
  professional  — 300 requests / minute
  enterprise    — 1000 requests / minute

Redis key: ``ratelimit:{tenant_id}:{window_start}`` (TTL = window_seconds)
The window is a fixed 60-second bucket, not a true sliding window,
but it is sufficient for the CA-firm use case with low burstiness.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Optional

logger = logging.getLogger(__name__)

PLAN_LIMITS: dict[str, int] = {
    'starter':      60,
    'professional': 300,
    'enterprise':   1000,
}

_WINDOW_SECONDS = 60
_DEFAULT_PLAN   = 'starter'


def _window_key(tenant_id: str, window_ts: int) -> str:
    return f'ratelimit:{tenant_id}:{window_ts}'


def _current_window() -> int:
    """Return the Unix timestamp of the start of the current 60-second window."""
    ts = int(time.time())
    return ts - (ts % _WINDOW_SECONDS)


def check_rate_limit(
    tenant_id: str,
    *,
    plan: str = _DEFAULT_PLAN,
    redis_client: Any,
) -> tuple[bool, int]:
    """Increment the counter and check against the plan limit.

    Returns:
        (allowed, remaining) — allowed=True means the request may proceed.
        remaining is the number of requests left in this window (0 if denied).
    """
    limit  = PLAN_LIMITS.get(plan, PLAN_LIMITS[_DEFAULT_PLAN])
    window = _current_window()
    key    = _window_key(tenant_id, window)

    count = redis_client.incr(key)
    if count == 1:
        redis_client.expire(key, _WINDOW_SECONDS)

    remaining = max(0, limit - count)
    allowed   = count <= limit

    if not allowed:
        logger.warning('rate_limiter: tenant=%s plan=%s count=%d limit=%d denied',
                       tenant_id, plan, count, limit)

    return allowed, remaining


def get_limit_for_plan(plan: str) -> int:
    """Return the request-per-minute limit for a plan name."""
    return PLAN_LIMITS.get(plan, PLAN_LIMITS[_DEFAULT_PLAN])
