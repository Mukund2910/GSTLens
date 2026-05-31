from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock, call

import pytest

from gst_ia_core.llm_router import (
    AllLLMsExhaustedError,
    LLMRouter,
    RateLimitError,
    _TIER_NAMES,
    _cooldown_key,
)
from gst_ia_core.models.request import ErrorCode

# ── Fake Redis (in-process dict, no real Redis needed) ────────────────────────

class FakeRedis:
    """Minimal Redis stub: exists / setex only."""

    def __init__(self) -> None:
        self._store: dict[str, str] = {}

    def exists(self, key: str) -> int:
        return 1 if key in self._store else 0

    def setex(self, key: str, ttl: int, value: str) -> None:
        self._store[key] = value  # TTL not simulated — tests expire manually

    def delete(self, key: str) -> None:
        self._store.pop(key, None)

    def set_cooled_down(self, model: str) -> None:
        self.setex(_cooldown_key(model), 60, '1')

    def clear_cooldown(self, model: str) -> None:
        self.delete(_cooldown_key(model))


# ── Helpers ───────────────────────────────────────────────────────────────────

_SENTINEL = object()


def _ok_llm(*, model: str, messages: list[dict], **kwargs: Any) -> object:
    return _SENTINEL


def _make_router(
    llm=None,
    redis: FakeRedis | None = None,
    cooldown_ttl: int = 60,
) -> tuple[LLMRouter, FakeRedis]:
    r = redis or FakeRedis()
    router = LLMRouter(r, llm or _ok_llm, cooldown_ttl=cooldown_ttl)
    return router, r


# ── Tier order ────────────────────────────────────────────────────────────────

class TestTierOrder:
    def test_three_tiers_defined(self):
        assert len(_TIER_NAMES) == 3

    def test_priority_order(self):
        # Free tiers are tried first; the paid model (gemini-2.5-pro) is
        # reserved as a fallback when free tiers fail. The single deliberate
        # paid-tier callsite lives in pr_format_detector.llm_detect_columns
        # and bypasses this router by design. No local-model tier exists.
        assert _TIER_NAMES[0] == 'gemini-2.5-flash'
        assert _TIER_NAMES[1] == 'gemini-2.5-flash-lite'
        assert _TIER_NAMES[2] == 'gemini-2.5-pro'

    def test_build_order_no_preference(self):
        order = LLMRouter._build_order(None)
        assert order == _TIER_NAMES

    def test_build_order_preferred_moves_to_front(self):
        order = LLMRouter._build_order('gemini-2.5-flash')
        assert order[0] == 'gemini-2.5-flash'
        assert set(order) == set(_TIER_NAMES)
        assert len(order) == len(_TIER_NAMES)

    def test_build_order_unknown_model_uses_default(self):
        order = LLMRouter._build_order('unknown-model')
        assert order == _TIER_NAMES


# ── Cooldown key format ───────────────────────────────────────────────────────

class TestCooldownKey:
    def test_key_format(self):
        assert _cooldown_key('gemini-2.5-pro') == 'llm_cooldown:gemini-2.5-pro'
        assert _cooldown_key('gemini-2.5-flash') == 'llm_cooldown:gemini-2.5-flash'


# ── is_cooling_down / set_cooldown ────────────────────────────────────────────

class TestCooldownMethods:
    def test_not_cooling_down_initially(self):
        router, _ = _make_router()
        assert not router.is_cooling_down('gemini-2.5-pro')

    def test_set_cooldown_marks_model(self):
        router, r = _make_router()
        router.set_cooldown('gemini-2.5-pro')
        assert router.is_cooling_down('gemini-2.5-pro')

    def test_set_cooldown_does_not_affect_other_models(self):
        router, _ = _make_router()
        router.set_cooldown('gemini-2.5-pro')
        assert not router.is_cooling_down('gemini-2.5-flash')
        assert not router.is_cooling_down('gemini-2.5-flash-lite')

    def test_set_cooldown_writes_to_redis_with_ttl(self):
        mock_redis = MagicMock()
        mock_redis.exists.return_value = 0
        router = LLMRouter(mock_redis, _ok_llm, cooldown_ttl=120)
        router.set_cooldown('gemini-2.5-flash')
        mock_redis.setex.assert_called_once_with(
            'llm_cooldown:gemini-2.5-flash', 120, '1'
        )

    def test_set_cooldown_custom_ttl(self):
        mock_redis = MagicMock()
        router = LLMRouter(mock_redis, _ok_llm)
        router.set_cooldown('gemini-2.5-pro', ttl=300)
        mock_redis.setex.assert_called_once_with(
            'llm_cooldown:gemini-2.5-pro', 300, '1'
        )


# ── invoke — happy path ───────────────────────────────────────────────────────

class TestInvokeHappyPath:
    def test_returns_llm_result(self):
        router, _ = _make_router()
        result = router.invoke(messages=[{'role': 'user', 'content': 'hello'}])
        assert result is _SENTINEL

    def test_uses_primary_tier_by_default(self):
        calls: list[str] = []

        def tracking_llm(*, model: str, messages: list[dict], **kwargs: Any) -> object:
            calls.append(model)
            return _SENTINEL

        router, _ = _make_router(llm=tracking_llm)
        router.invoke(messages=[])
        # Default tier is the free-tier flash model (paid Pro is fallback only).
        assert calls == ['gemini-2.5-flash']

    def test_preferred_model_tried_first(self):
        calls: list[str] = []

        def tracking_llm(*, model: str, messages: list[dict], **kwargs: Any) -> object:
            calls.append(model)
            return _SENTINEL

        router, _ = _make_router(llm=tracking_llm)
        router.invoke(messages=[], model='gemini-2.5-flash')
        assert calls == ['gemini-2.5-flash']

    def test_kwargs_passed_to_llm(self):
        received: dict = {}

        def capturing_llm(*, model: str, messages: list[dict], **kwargs: Any) -> object:
            received.update(kwargs)
            return _SENTINEL

        router, _ = _make_router(llm=capturing_llm)
        router.invoke(messages=[], temperature=0.7, max_tokens=512)
        assert received['temperature'] == 0.7
        assert received['max_tokens'] == 512


# ── invoke — cooldown skips tier ──────────────────────────────────────────────

class TestCooldownBlocksTier:
    def test_cooled_down_tier_skipped(self):
        calls: list[str] = []

        def tracking_llm(*, model: str, messages: list[dict], **kwargs: Any) -> object:
            calls.append(model)
            return _SENTINEL

        router, r = _make_router(llm=tracking_llm)
        # Tier order: flash → flash-lite → pro (no local fallback).
        # Cooling down the primary (flash) falls back to flash-lite.
        r.set_cooled_down('gemini-2.5-flash')
        router.invoke(messages=[])
        assert calls == ['gemini-2.5-flash-lite']

    def test_first_two_tiers_cooled_uses_third(self):
        calls: list[str] = []

        def tracking_llm(*, model: str, messages: list[dict], **kwargs: Any) -> object:
            calls.append(model)
            return _SENTINEL

        router, r = _make_router(llm=tracking_llm)
        r.set_cooled_down('gemini-2.5-flash')
        r.set_cooled_down('gemini-2.5-flash-lite')
        router.invoke(messages=[])
        # Tier 3 is the paid Pro model — the documented free-tier-exhausted
        # fallback. The router has now earned the paid call.
        assert calls == ['gemini-2.5-pro']

    def test_all_tiers_cooled_raises_exhausted(self):
        calls: list[str] = []

        def tracking_llm(*, model: str, messages: list[dict], **kwargs: Any) -> object:
            calls.append(model)
            return _SENTINEL

        router, r = _make_router(llm=tracking_llm)
        r.set_cooled_down('gemini-2.5-flash')
        r.set_cooled_down('gemini-2.5-flash-lite')
        r.set_cooled_down('gemini-2.5-pro')
        # No local fallback tier — all Gemini tiers cooled → exhausted.
        with pytest.raises(AllLLMsExhaustedError):
            router.invoke(messages=[])
        assert calls == []

    def test_preferred_model_cooled_falls_back_to_tier_order(self):
        calls: list[str] = []

        def tracking_llm(*, model: str, messages: list[dict], **kwargs: Any) -> object:
            calls.append(model)
            return _SENTINEL

        router, r = _make_router(llm=tracking_llm)
        r.set_cooled_down('gemini-2.5-flash')
        router.invoke(messages=[], model='gemini-2.5-flash')
        # Preferred (flash) skipped; next in tier order is flash-lite.
        assert calls == ['gemini-2.5-flash-lite']


# ── invoke — rate-limit triggers cooldown ─────────────────────────────────────

class TestRateLimitTriggersCooldown:
    def test_rate_limit_sets_cooldown_and_falls_back(self):
        # The first tier (flash) rate-limits; router cools it down and
        # falls back to the next tier (flash-lite) successfully.
        call_count = [0]

        def flaky_llm(*, model: str, messages: list[dict], **kwargs: Any) -> object:
            call_count[0] += 1
            if model == 'gemini-2.5-flash':
                raise RateLimitError('quota exceeded')
            return _SENTINEL

        router, r = _make_router(llm=flaky_llm)
        result = router.invoke(messages=[])
        assert result is _SENTINEL
        assert router.is_cooling_down('gemini-2.5-flash')
        assert not router.is_cooling_down('gemini-2.5-flash-lite')

    def test_rate_limit_on_multiple_tiers(self):
        # First two free tiers rate-limit; the paid Pro tier picks up the load.
        def multi_flaky(*, model: str, messages: list[dict], **kwargs: Any) -> object:
            if model in ('gemini-2.5-flash', 'gemini-2.5-flash-lite'):
                raise RateLimitError()
            return _SENTINEL

        router, _ = _make_router(llm=multi_flaky)
        result = router.invoke(messages=[])
        assert result is _SENTINEL
        assert router.is_cooling_down('gemini-2.5-flash')
        assert router.is_cooling_down('gemini-2.5-flash-lite')
        assert not router.is_cooling_down('gemini-2.5-pro')


# ── invoke — all tiers exhausted ─────────────────────────────────────────────

class TestAllTiersExhausted:
    def test_all_cooled_raises_all_llms_exhausted(self):
        router, r = _make_router()
        for m in _TIER_NAMES:
            r.set_cooled_down(m)
        with pytest.raises(AllLLMsExhaustedError) as exc_info:
            router.invoke(messages=[])
        assert exc_info.value.code == ErrorCode.ALL_LLMS_EXHAUSTED

    def test_all_rate_limited_raises_all_llms_exhausted(self):
        def always_fails(*, model: str, messages: list[dict], **kwargs: Any) -> object:
            raise RateLimitError('all models exhausted')

        router, _ = _make_router(llm=always_fails)
        with pytest.raises(AllLLMsExhaustedError) as exc_info:
            router.invoke(messages=[])
        assert exc_info.value.code == ErrorCode.ALL_LLMS_EXHAUSTED

    def test_all_llms_exhausted_error_message(self):
        router, r = _make_router()
        for m in _TIER_NAMES:
            r.set_cooled_down(m)
        with pytest.raises(AllLLMsExhaustedError) as exc_info:
            router.invoke(messages=[])
        assert 'exhausted' in str(exc_info.value).lower()

    def test_error_code_is_all_llms_exhausted(self):
        err = AllLLMsExhaustedError()
        assert err.code == ErrorCode.ALL_LLMS_EXHAUSTED


# ── Redis isolation: cooldown is per-model key ─────────────────────────────────

class TestRedisIsolation:
    def test_each_model_has_independent_cooldown_key(self):
        # Cooling down one model must not implicitly cool any other tier.
        router, r = _make_router()
        cooled = 'gemini-2.5-pro'
        router.set_cooldown(cooled)
        for m in _TIER_NAMES:
            if m == cooled:
                continue
            assert not router.is_cooling_down(m), f'{m} should not be cooling down'

    def test_cooldown_cleared_after_delete(self):
        router, r = _make_router()
        router.set_cooldown('gemini-2.5-pro')
        assert router.is_cooling_down('gemini-2.5-pro')
        r.clear_cooldown('gemini-2.5-pro')
        assert not router.is_cooling_down('gemini-2.5-pro')

    def test_shared_redis_simulates_multi_worker(self):
        """Two router instances sharing the same Redis see each other's cooldowns."""
        shared_redis = FakeRedis()
        router_a = LLMRouter(shared_redis, _ok_llm)
        router_b = LLMRouter(shared_redis, _ok_llm)

        router_a.set_cooldown('gemini-2.5-pro')
        assert router_b.is_cooling_down('gemini-2.5-pro')
