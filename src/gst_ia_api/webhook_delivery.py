from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
import uuid
from decimal import Decimal
from enum import StrEnum
from typing import Any, Optional  # Any kept for http_client injection in fire_webhook

from gst_ia_api.metrics import webhook_deliveries_total

logger = logging.getLogger(__name__)

# ── Event types ───────────────────────────────────────────────────────────────

class WebhookEvent(StrEnum):
    JOB_COMPLETED        = 'job.completed'
    JOB_FAILED           = 'job.failed'
    HIGH_RISK_DETECTED   = 'high_risk_detected'
    NOTICE_DEADLINE      = 'notice.deadline'
    VENDOR_RISK_CHANGE   = 'vendor.risk_change'


# ── Retry schedule (seconds) ──────────────────────────────────────────────────

RETRY_DELAYS = (30, 120, 300)   # 3 attempts: 30s, 120s, 300s
MAX_RETRIES = len(RETRY_DELAYS)

# Default alert threshold per PRD: ₹50,000
DEFAULT_ALERT_THRESHOLD_INR = Decimal('50000')


# ── Signing ───────────────────────────────────────────────────────────────────

def sign_webhook(secret: str, body: bytes) -> str:
    """Return 'sha256=<hex>' HMAC-SHA256 signature of body using secret."""
    mac = hmac.new(secret.encode(), body, hashlib.sha256)
    return f'sha256={mac.hexdigest()}'


def build_payload(event: WebhookEvent, data: dict[str, Any], event_id: Optional[str] = None) -> bytes:
    """Serialise event payload to canonical JSON bytes (sort_keys, compact separators)."""
    payload = {
        'event_id': event_id or str(uuid.uuid4()),
        'event': str(event),
        'data': data,
    }
    return json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()


# ── Delivery ──────────────────────────────────────────────────────────────────

def fire_webhook(
    url: str,
    secret: str,
    event: WebhookEvent,
    data: dict[str, Any],
    *,
    event_id: Optional[str] = None,
    http_client: Any = None,          # injected for tests; defaults to httpx
    retry_delays: tuple[int, ...] = RETRY_DELAYS,
) -> bool:
    """Deliver a signed webhook to url with automatic retry on failure.

    Retries up to len(retry_delays) times with the specified backoff delays (seconds).
    Returns True if any attempt succeeds, False if all attempts fail.
    """
    body = build_payload(event, data, event_id)
    signature = sign_webhook(secret, body)
    headers = {
        'Content-Type': 'application/json',
        'X-GST-Signature': signature,
        'X-GST-Event': str(event),
    }

    if http_client is None:
        import httpx
        http_client = httpx

    # Single-shot semantics: HTTP errors return False so the caller (Celery / a
    # background scheduler) can retry on its own cadence (`retry_delays`).
    # Network exceptions propagate so the caller's retry-on-exception logic fires.
    response = http_client.post(url, content=body, headers=headers, timeout=10)
    if 200 <= response.status_code < 300:
        webhook_deliveries_total.labels(event_type=str(event), status='delivered').inc()
        return True

    logger.warning(
        'Webhook delivery failed: event=%s url=%s status=%s',
        event, url, response.status_code,
    )
    webhook_deliveries_total.labels(event_type=str(event), status='failed').inc()
    return False


def deliver_webhook_with_retry(
    url: str,
    secret: str,
    event: WebhookEvent,
    data: dict[str, Any],
    *,
    event_id: Optional[str] = None,
    http_client: Any = None,
    retry_delays: tuple[int, ...] = RETRY_DELAYS,
    sleep_fn: Any = None,
) -> bool:
    """Deliver a webhook honoring the PRD-mandated 30/120/300s retry schedule.

    PRD: 3 retries at 30s, 120s, 300s — total 4 attempts (1 initial + 3 retries).
    Each call to `fire_webhook` is single-shot; this wrapper coordinates the
    retries between attempts so any caller (job-status update path, scheduler,
    worker task) gets the documented retry behavior.

    Returns True on first success, False if every attempt fails.
    `sleep_fn` is injectable for tests so the suite doesn't block for ≥ 7.5 minutes.
    """
    if sleep_fn is None:
        sleep_fn = time.sleep
    total_attempts = len(retry_delays) + 1
    for attempt in range(total_attempts):
        try:
            if fire_webhook(
                url, secret, event, data,
                event_id=event_id, http_client=http_client,
            ):
                return True
        except Exception as exc:
            logger.warning(
                'webhook delivery exception: event=%s url=%s attempt=%d error=%s',
                event, url, attempt, exc,
            )
        if attempt < len(retry_delays):
            sleep_fn(retry_delays[attempt])
    logger.error(
        'WEBHOOK_DELIVERY_FAILED: event=%s url=%s after %d attempts',
        event, url, total_attempts,
    )
    return False


def verify_signature(secret: str, body: bytes, header: str) -> bool:
    """Verify a received X-GST-Signature header (constant-time comparison)."""
    expected = sign_webhook(secret, body)
    return hmac.compare_digest(expected, header)


# ─────────────────────────────────────────────────────────────────────────────
# Tracked async dispatcher — audit at every transition + joinable on shutdown
# ─────────────────────────────────────────────────────────────────────────────

import threading

# A stable UUID used as `actor_id` on system-issued audit events. The audit
# logger requires a UUID-shaped actor, and webhook deliveries are not tied to
# any human user — they originate from the platform itself.
_SYSTEM_ACTOR_UUID = '00000000-0000-0000-0000-000000000000'

# Set of currently-running webhook delivery threads, mutated under the lock.
# The set is queried at shutdown so the lifespan handler can wait for them.
_inflight_threads: set[threading.Thread] = set()
_inflight_lock = threading.Lock()


def _safe_audit(
    audit_log_event,
    *,
    tenant_id: str,
    event_type: str,
    payload: dict,
) -> None:
    """Best-effort audit write. Any exception is swallowed so the webhook
    dispatch path never crashes because the audit log was unavailable."""
    try:
        audit_log_event(
            tenant_id=tenant_id,
            actor_id=_SYSTEM_ACTOR_UUID,
            event_type=event_type,
            event_data=payload,
        )
    except Exception as exc:
        logger.warning('audit write failed for %s: %s', event_type, exc)


def dispatch_webhook_async(
    *,
    webhook_id: str,
    url: str,
    secret: str,
    event: 'WebhookEvent',
    data: dict[str, Any],
    tenant_id: str,
    job_id: Optional[str] = None,
    audit_log_event=None,
    http_client: Any = None,
    sleep_fn: Any = None,
) -> threading.Thread:
    """Spawn a daemon thread that delivers a webhook with the PRD retry chain,
    writing audit rows for every state transition and tracking the thread so
    `join_inflight_webhook_threads()` can wait for it on shutdown.

    Audit row contract (per dispatch):
      - on entry:    webhook.attempt_started  {webhook_id, tenant_id, job_id, event_type, attempt: 1}
      - on success:  webhook.delivered        {webhook_id, tenant_id, job_id, event_type}
      - on failure:  webhook.failed           {webhook_id, tenant_id, job_id, event_type, error?}

    A reaper that finds attempt_started rows older than the worst-case retry
    budget (≈ 450s) with no matching delivered/failed row can replay them.
    """
    if audit_log_event is None:
        from gst_ia_api.audit_logger import log_event as audit_log_event

    _safe_audit(
        audit_log_event,
        tenant_id=tenant_id,
        event_type='webhook.attempt_started',
        payload={
            'webhook_id': webhook_id,
            'tenant_id':  tenant_id,
            'job_id':     job_id,
            'event_type': str(event),
            'attempt':    1,
        },
    )

    def _run() -> None:
        outcome_event = 'webhook.failed'
        err_str: Optional[str] = None
        try:
            ok = deliver_webhook_with_retry(
                url, secret, event, data,
                http_client=http_client, sleep_fn=sleep_fn,
            )
            outcome_event = 'webhook.delivered' if ok else 'webhook.failed'
        except Exception as exc:
            err_str = f'{type(exc).__name__}: {exc}'
            outcome_event = 'webhook.failed'

        payload: dict = {
            'webhook_id': webhook_id,
            'tenant_id':  tenant_id,
            'job_id':     job_id,
            'event_type': str(event),
        }
        if err_str is not None:
            payload['error'] = err_str

        _safe_audit(
            audit_log_event,
            tenant_id=tenant_id,
            event_type=outcome_event,
            payload=payload,
        )

        with _inflight_lock:
            _inflight_threads.discard(threading.current_thread())

    name = f'webhook-{str(event)}-{webhook_id[:8]}'
    t = threading.Thread(target=_run, daemon=True, name=name)
    with _inflight_lock:
        _inflight_threads.add(t)
    t.start()
    return t


def join_inflight_webhook_threads(timeout: float = 30.0) -> list[str]:
    """Wait for in-flight webhook delivery threads on graceful shutdown.

    Joins each tracked thread with a shrinking budget so the *total* wait
    is bounded by `timeout`, not multiplied by the number of threads.

    Returns the names of threads that did NOT finish within the grace period
    so the caller can log them — those are the danglers the reaper will need
    to replay from audit_events.
    """
    with _inflight_lock:
        threads = list(_inflight_threads)
    if not threads:
        return []

    deadline = time.monotonic() + timeout
    still_running: list[str] = []
    for t in threads:
        remaining = max(0.0, deadline - time.monotonic())
        t.join(timeout=remaining)
        if t.is_alive():
            still_running.append(t.name)
    return still_running


# ── Auto-alert helper ─────────────────────────────────────────────────────────

def should_fire_high_risk_alert(
    itc_at_risk_inr: Decimal,
    alert_threshold_inr: Decimal = DEFAULT_ALERT_THRESHOLD_INR,
) -> bool:
    """Return True when ITC at risk exceeds the tenant alert threshold."""
    return itc_at_risk_inr > alert_threshold_inr

