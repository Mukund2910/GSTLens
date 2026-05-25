"""Feature flags with gradual rollout via Redis.

Bucket assignment is deterministic: same tenant + flag always maps to the
same 0–99 bucket so a tenant's experience is stable across requests and
workers.  Redis stores overrides; the in-process FEATURE_FLAG_REGISTRY is
the authoritative default so the system works with no Redis connection.

Flags are updated in Redis without deployment — zero-risk rollout.
"""
from __future__ import annotations

import hashlib
import json
import logging
from typing import Any, Optional

from gst_ia_api.metrics import feature_flag_evaluations_total

logger = logging.getLogger(__name__)

# ── Flag registry (source of truth for defaults) ──────────────────────────────

FEATURE_FLAG_REGISTRY: dict[str, dict] = {
    'marg_erp_parser':        {'enabled_pct': 10,  'enabled_tenants': []},
    'whatsapp_mcp':           {'enabled_pct': 0,   'enabled_tenants': ['beta_ca_1']},
    'vector_notice_memory':   {'enabled_pct': 100, 'enabled_tenants': []},
    'ewaybill_gstin_check':   {'enabled_pct': 25,  'enabled_tenants': []},
    'read_replica_analytics': {'enabled_pct': 50,  'enabled_tenants': []},
    'isd_task':               {'enabled_pct': 0,   'enabled_tenants': []},
    'drc03_notice_type':      {'enabled_pct': 10,  'enabled_tenants': []},
}

ALL_FLAGS: frozenset[str] = frozenset(FEATURE_FLAG_REGISTRY)


# ── Bucket assignment ─────────────────────────────────────────────────────────

def compute_bucket(flag: str, tenant_id: str) -> int:
    """Return a consistent 0–99 bucket for (flag, tenant_id).

    Uses SHA-256 of the combined key so the assignment is:
    - Deterministic: same inputs always produce the same bucket.
    - Well-distributed: no clustering around specific values.
    - Stable: renaming tenants would change their bucket, but tenant_id UUIDs
      never change so stability is guaranteed in practice.
    """
    digest = hashlib.sha256(f'{flag}:{tenant_id}'.encode()).hexdigest()
    return int(digest, 16) % 100


# ── Config resolution ─────────────────────────────────────────────────────────

def _get_flag_config(
    flag: str,
    *,
    redis_client: Optional[Any] = None,
) -> Optional[dict]:
    """Return the live flag config from Redis, falling back to the registry.

    Redis key: ``feature_flag:{flag}`` — a hash with fields:
      - ``enabled_pct``      (int, 0–100)
      - ``enabled_tenants``  (JSON-encoded list of tenant_id strings)

    Returns None only for completely unknown flags (not in registry or Redis).
    """
    if flag not in FEATURE_FLAG_REGISTRY and redis_client is None:
        return None

    defaults = FEATURE_FLAG_REGISTRY.get(flag, {})

    if redis_client is None:
        return defaults

    try:
        raw = redis_client.hgetall(f'feature_flag:{flag}')
        if not raw:
            return defaults

        # hgetall returns bytes keys/values from real Redis
        def _decode(v: Any) -> str:
            return v.decode() if isinstance(v, bytes) else str(v)

        config: dict = dict(defaults)  # start from registry defaults

        if b'enabled_pct' in raw or 'enabled_pct' in raw:
            pct_key = b'enabled_pct' if b'enabled_pct' in raw else 'enabled_pct'
            config['enabled_pct'] = int(_decode(raw[pct_key]))

        if b'enabled_tenants' in raw or 'enabled_tenants' in raw:
            et_key = b'enabled_tenants' if b'enabled_tenants' in raw else 'enabled_tenants'
            config['enabled_tenants'] = json.loads(_decode(raw[et_key]))

        return config
    except Exception as exc:
        logger.warning('feature_flags: Redis read failed for %r: %s — using defaults', flag, exc)
        return defaults


# ── Public API ────────────────────────────────────────────────────────────────

def feature_enabled(
    flag: str,
    tenant_id: str,
    *,
    redis_client: Optional[Any] = None,
) -> bool:
    """Return True if ``flag`` is enabled for ``tenant_id``.

    Resolution order:
    1. ``enabled_tenants`` list — explicit allow-list (bypasses bucket).
    2. Bucket check — ``bucket < enabled_pct`` (0 % → never, 100 % → always).
    3. Unknown flag → False (fail-closed).
    """
    config = _get_flag_config(flag, redis_client=redis_client)
    if config is None:
        logger.debug('feature_flags: unknown flag %r — returning False', flag)
        feature_flag_evaluations_total.labels(flag=flag, result='false').inc()
        return False

    # Explicit tenant allow-list bypasses the bucket
    enabled_tenants: list[str] = config.get('enabled_tenants', [])
    if tenant_id in enabled_tenants:
        feature_flag_evaluations_total.labels(flag=flag, result='true').inc()
        return True

    enabled_pct = int(config.get('enabled_pct', 0))

    # Fast-path: 0 % → never, 100 % → always (avoids hashing)
    if enabled_pct <= 0:
        feature_flag_evaluations_total.labels(flag=flag, result='false').inc()
        return False
    if enabled_pct >= 100:
        feature_flag_evaluations_total.labels(flag=flag, result='true').inc()
        return True

    bucket = compute_bucket(flag, tenant_id)
    result = bucket < enabled_pct
    feature_flag_evaluations_total.labels(flag=flag, result=str(result).lower()).inc()
    return result


def set_flag(
    flag: str,
    *,
    enabled_pct: int,
    enabled_tenants: Optional[list[str]] = None,
    redis_client: Any,
) -> None:
    """Write or update a flag's config in Redis.

    Validates that ``enabled_pct`` is in 0–100 range.
    """
    if not (0 <= enabled_pct <= 100):
        raise ValueError(f'enabled_pct must be 0–100, got {enabled_pct}')
    redis_client.hset(
        f'feature_flag:{flag}',
        mapping={
            'enabled_pct': str(enabled_pct),
            'enabled_tenants': json.dumps(enabled_tenants or []),
        },
    )
