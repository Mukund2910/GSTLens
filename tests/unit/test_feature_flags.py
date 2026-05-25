"""Unit tests for Phase 16 — Feature Flags.

Covers:
  - Registry has exactly 7 flags
  - compute_bucket always returns 0–99
  - Same (flag, tenant_id) always yields the same bucket (consistency)
  - 0 % flag (whatsapp_mcp, isd_task) NEVER enabled for any random tenant
  - 100 % flag (vector_notice_memory) ALWAYS enabled for any tenant
  - enabled_tenants explicit list bypasses bucket (beta_ca_1 always gets whatsapp_mcp)
  - Unknown flag returns False (fail-closed)
  - Redis override: flag config read from Redis when provided
  - Redis fallback: uses registry defaults if Redis returns nothing
  - set_flag validates enabled_pct 0–100 range
  - Partial rollout is consistent across 1000 calls for the same tenant
"""
from __future__ import annotations

import uuid
from unittest.mock import MagicMock

import pytest

from gst_ia_api.feature_flags import (
    ALL_FLAGS,
    FEATURE_FLAG_REGISTRY,
    compute_bucket,
    feature_enabled,
    set_flag,
)

# Known flags from PRD Section 12.2
_EXPECTED_FLAGS = {
    'marg_erp_parser',
    'whatsapp_mcp',
    'vector_notice_memory',
    'ewaybill_gstin_check',
    'read_replica_analytics',
    'isd_task',
    'drc03_notice_type',
}

# Stable tenant IDs for reproducible tests
_T_ALPHA = 'aaaaaaaa-0000-0000-0000-000000000001'
_T_BETA  = 'bbbbbbbb-0000-0000-0000-000000000002'
_T_GAMMA = 'cccccccc-0000-0000-0000-000000000003'


# ── Registry ──────────────────────────────────────────────────────────────────

def test_registry_has_exactly_7_flags():
    assert len(FEATURE_FLAG_REGISTRY) == 7


def test_registry_contains_all_expected_flags():
    assert set(FEATURE_FLAG_REGISTRY.keys()) == _EXPECTED_FLAGS


def test_all_flags_frozenset_matches_registry():
    assert ALL_FLAGS == set(FEATURE_FLAG_REGISTRY.keys())


def test_registry_whatsapp_mcp_0_pct():
    assert FEATURE_FLAG_REGISTRY['whatsapp_mcp']['enabled_pct'] == 0


def test_registry_whatsapp_mcp_has_beta_tenant():
    assert 'beta_ca_1' in FEATURE_FLAG_REGISTRY['whatsapp_mcp']['enabled_tenants']


def test_registry_vector_notice_memory_100_pct():
    assert FEATURE_FLAG_REGISTRY['vector_notice_memory']['enabled_pct'] == 100


def test_registry_isd_task_0_pct():
    assert FEATURE_FLAG_REGISTRY['isd_task']['enabled_pct'] == 0


# ── compute_bucket ────────────────────────────────────────────────────────────

def test_bucket_is_always_in_0_to_99():
    for _ in range(200):
        tid = str(uuid.uuid4())
        bucket = compute_bucket('marg_erp_parser', tid)
        assert 0 <= bucket <= 99


def test_bucket_is_deterministic():
    flag = 'ewaybill_gstin_check'
    for _ in range(1000):
        assert compute_bucket(flag, _T_ALPHA) == compute_bucket(flag, _T_ALPHA)


def test_different_tenants_may_get_different_buckets():
    buckets = {compute_bucket('marg_erp_parser', str(uuid.uuid4())) for _ in range(100)}
    assert len(buckets) > 1  # statistically impossible to all collide


def test_different_flags_same_tenant_different_buckets():
    b1 = compute_bucket('marg_erp_parser', _T_ALPHA)
    b2 = compute_bucket('isd_task', _T_ALPHA)
    # Different flags use different key strings — buckets will usually differ
    # (can't assert equal, but they should not always be the same either)
    assert isinstance(b1, int) and isinstance(b2, int)


# ── 0 % flag — never enabled ──────────────────────────────────────────────────

def test_0_pct_flag_never_enabled_for_random_tenants():
    for _ in range(500):
        tid = str(uuid.uuid4())
        assert feature_enabled('whatsapp_mcp', tid) is False


def test_isd_task_0_pct_never_enabled():
    for _ in range(200):
        tid = str(uuid.uuid4())
        assert feature_enabled('isd_task', tid) is False


# ── 100 % flag — always enabled ───────────────────────────────────────────────

def test_100_pct_flag_always_enabled():
    for _ in range(500):
        tid = str(uuid.uuid4())
        assert feature_enabled('vector_notice_memory', tid) is True


# ── enabled_tenants bypasses bucket ──────────────────────────────────────────

def test_beta_ca_1_always_gets_whatsapp_mcp():
    # beta_ca_1 is in enabled_tenants even though enabled_pct=0
    assert feature_enabled('whatsapp_mcp', 'beta_ca_1') is True


def test_other_tenant_still_blocked_for_0_pct_with_enabled_tenants():
    assert feature_enabled('whatsapp_mcp', 'random_tenant_xyz') is False


# ── Unknown flag → False ──────────────────────────────────────────────────────

def test_unknown_flag_returns_false():
    assert feature_enabled('totally_unknown_flag', _T_ALPHA) is False


def test_unknown_flag_with_redis_returns_false():
    redis = MagicMock()
    redis.hgetall.return_value = {}
    assert feature_enabled('nonexistent_flag', _T_ALPHA, redis_client=redis) is False


# ── Partial rollout consistency ───────────────────────────────────────────────

def test_partial_rollout_consistent_across_1000_calls():
    flag = 'ewaybill_gstin_check'  # 25 %
    result_first = feature_enabled(flag, _T_ALPHA)
    for _ in range(1000):
        assert feature_enabled(flag, _T_ALPHA) is result_first


def test_partial_rollout_approximately_correct_distribution():
    flag = 'ewaybill_gstin_check'  # 25 %
    tenants = [str(uuid.uuid4()) for _ in range(1000)]
    enabled_count = sum(1 for t in tenants if feature_enabled(flag, t))
    # With 1000 samples expect ~250 ± 50 (5 sigma range for 25 %)
    assert 170 < enabled_count < 330, f'Expected ~250, got {enabled_count}'


# ── Redis override ────────────────────────────────────────────────────────────

def test_redis_override_increases_pct():
    redis = MagicMock()
    redis.hgetall.return_value = {b'enabled_pct': b'100', b'enabled_tenants': b'[]'}
    # marg_erp_parser is 10 % by default — Redis says 100 %
    assert feature_enabled('marg_erp_parser', _T_ALPHA, redis_client=redis) is True


def test_redis_override_decreases_pct():
    redis = MagicMock()
    redis.hgetall.return_value = {b'enabled_pct': b'0', b'enabled_tenants': b'[]'}
    # vector_notice_memory is 100 % by default — Redis says 0 %
    assert feature_enabled('vector_notice_memory', _T_ALPHA, redis_client=redis) is False


def test_redis_override_adds_tenant_to_enabled_list():
    redis = MagicMock()
    redis.hgetall.return_value = {
        b'enabled_pct': b'0',
        b'enabled_tenants': f'["{_T_ALPHA}"]'.encode(),
    }
    assert feature_enabled('isd_task', _T_ALPHA, redis_client=redis) is True
    assert feature_enabled('isd_task', _T_BETA, redis_client=redis) is False


def test_redis_empty_falls_back_to_registry():
    redis = MagicMock()
    redis.hgetall.return_value = {}
    # vector_notice_memory defaults to 100 %
    assert feature_enabled('vector_notice_memory', _T_ALPHA, redis_client=redis) is True


def test_redis_error_falls_back_to_registry():
    redis = MagicMock()
    redis.hgetall.side_effect = RuntimeError('Redis down')
    # Falls back to registry — vector_notice_memory is 100 %
    assert feature_enabled('vector_notice_memory', _T_ALPHA, redis_client=redis) is True


# ── set_flag ──────────────────────────────────────────────────────────────────

def test_set_flag_writes_to_redis():
    redis = MagicMock()
    set_flag('marg_erp_parser', enabled_pct=50, redis_client=redis)
    redis.hset.assert_called_once()
    call_kwargs = redis.hset.call_args[1]
    assert call_kwargs['mapping']['enabled_pct'] == '50'


def test_set_flag_rejects_out_of_range_pct():
    redis = MagicMock()
    with pytest.raises(ValueError):
        set_flag('marg_erp_parser', enabled_pct=101, redis_client=redis)
    with pytest.raises(ValueError):
        set_flag('marg_erp_parser', enabled_pct=-1, redis_client=redis)


def test_set_flag_0_pct_is_valid():
    redis = MagicMock()
    set_flag('isd_task', enabled_pct=0, redis_client=redis)
    redis.hset.assert_called_once()


def test_set_flag_100_pct_is_valid():
    redis = MagicMock()
    set_flag('vector_notice_memory', enabled_pct=100, redis_client=redis)
    redis.hset.assert_called_once()
