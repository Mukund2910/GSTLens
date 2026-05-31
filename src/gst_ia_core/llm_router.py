from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional, Protocol, runtime_checkable

from prometheus_client import Counter

from gst_ia_core.models.request import ErrorCode

llm_calls_total = Counter(
    'gst_ia_llm_calls_total',
    'Total LLM invocations',
    ['model', 'node', 'fell_back'],
)

# ── Model tiers in priority order ─────────────────────────────────────────────

@dataclass(frozen=True)
class _Tier:
    model: str

# Free tiers are tried first; the paid model (`gemini-2.5-pro`) is reserved
# for cases where free tiers fail (rate-limited, low-confidence output, etc.).
# The single deliberate paid-tier callsite for hard structured-extraction work
# is `pr_format_detector.llm_detect_columns`, which bypasses this router and
# pins `gemini-2.5-pro` directly per the PR-parsing production policy.
# No local-model fallback: when all Gemini tiers are exhausted the router raises
# AllLLMsExhaustedError rather than calling a local Ollama model.
_TIERS: list[_Tier] = [
    _Tier('gemini-2.5-flash'),
    _Tier('gemini-2.5-flash-lite'),
    _Tier('gemini-2.5-pro'),
]

_TIER_NAMES: list[str] = [t.model for t in _TIERS]

_DEFAULT_COOLDOWN_TTL = 60  # seconds


# ── Redis protocol (duck-typed so tests can inject a fake) ─────────────────────

@runtime_checkable
class RedisClient(Protocol):
    def exists(self, key: str) -> int: ...
    def setex(self, key: str, ttl: int, value: str) -> None: ...


# ── LLM callable protocol ─────────────────────────────────────────────────────

@runtime_checkable
class LLMCallable(Protocol):
    def __call__(self, *, model: str, messages: list[dict], **kwargs: Any) -> Any: ...


# ── Sentinel exception the LLM callable raises on rate-limit ─────────────────

class RateLimitError(Exception):
    """Raised by the LLM callable when a model returns HTTP 429 / quota exceeded.

    *retry_after* — seconds to wait before retrying this model.
      Use a large value (e.g. 86400) when the daily quota is exhausted so the
      router skips this model for the rest of the day.
    """
    def __init__(self, msg: str = '', retry_after: int = 0) -> None:
        super().__init__(msg)
        self.retry_after = retry_after  # 0 means use the router's default cooldown_ttl


# ── Router error ──────────────────────────────────────────────────────────────

class AllLLMsExhaustedError(Exception):
    """Raised when every tier is on cooldown simultaneously."""

    def __init__(self) -> None:
        super().__init__('All LLM tiers exhausted — every model is on cooldown')
        self.code = ErrorCode.ALL_LLMS_EXHAUSTED


# ── LLMRouter ─────────────────────────────────────────────────────────────────

class LLMRouter:
    """Redis-backed, 4-tier LLM fallback router.

    Cooldown keys are global (`llm_cooldown:{model}`) so state is shared
    across all Celery workers hitting the same Redis instance.

    Usage::

        response = router.invoke(messages=[...])                     # auto-select tier
        response = router.invoke(messages=[...], model='gemini-2.5-flash')  # prefer tier
    """

    def __init__(
        self,
        redis_client: RedisClient,
        llm_callable: LLMCallable,
        cooldown_ttl: int = _DEFAULT_COOLDOWN_TTL,
    ) -> None:
        self._redis = redis_client
        self._llm = llm_callable
        self._cooldown_ttl = cooldown_ttl

    # ── Public API ────────────────────────────────────────────────────────────

    def invoke(
        self,
        messages: list[dict],
        *,
        model: Optional[str] = None,
        node: str = 'unknown',
        **kwargs: Any,
    ) -> Any:
        """Try tiers in order, skipping cooled-down ones.

        If *model* is given that tier is tried first; remaining tiers follow
        in standard priority order so the caller always gets the best
        available model.
        """
        order = self._build_order(model)
        first_available = order[0]
        for m in order:
            if self.is_cooling_down(m):
                continue
            try:
                result = self._llm(model=m, messages=messages, **kwargs)
                fell_back = 'true' if m != first_available else 'false'
                llm_calls_total.labels(model=m, node=node, fell_back=fell_back).inc()
                return result
            except RateLimitError as _rl_err:
                ttl = _rl_err.retry_after or self._cooldown_ttl
                self.set_cooldown(m, ttl)
        raise AllLLMsExhaustedError()

    def is_cooling_down(self, model: str) -> bool:
        """Return True if *model* has an active cooldown key in Redis."""
        return bool(self._redis.exists(_cooldown_key(model)))

    def set_cooldown(self, model: str, ttl: Optional[int] = None) -> None:
        """Set (or refresh) the Redis cooldown key for *model*."""
        self._redis.setex(_cooldown_key(model), ttl or self._cooldown_ttl, '1')

    # ── Internal helpers ──────────────────────────────────────────────────────

    @staticmethod
    def _build_order(preferred: Optional[str]) -> list[str]:
        """Return the tier walk order, with *preferred* model moved to front."""
        if preferred is None or preferred not in _TIER_NAMES:
            return _TIER_NAMES
        rest = [m for m in _TIER_NAMES if m != preferred]
        return [preferred, *rest]


def _cooldown_key(model: str) -> str:
    return f'llm_cooldown:{model}'
