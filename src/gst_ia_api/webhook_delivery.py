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

    for attempt in range(len(retry_delays) + 1):
        try:
            response = http_client.post(url, content=body, headers=headers, timeout=10)
            if 200 <= response.status_code < 300:
                webhook_deliveries_total.labels(event_type=str(event), status='delivered').inc()
                return True
            logger.warning(
                'Webhook delivery failed: event=%s url=%s status=%s attempt=%d',
                event, url, response.status_code, attempt,
            )
        except Exception as exc:
            logger.warning(
                'Webhook delivery error: event=%s url=%s error=%s attempt=%d',
                event, url, exc, attempt,
            )

        if attempt < len(retry_delays):
            time.sleep(retry_delays[attempt])

    logger.error('WEBHOOK_DELIVERY_FAILED: event=%s url=%s all attempts exhausted', event, url)
    webhook_deliveries_total.labels(event_type=str(event), status='failed').inc()
    return False


def verify_signature(secret: str, body: bytes, header: str) -> bool:
    """Verify a received X-GST-Signature header (constant-time comparison)."""
    expected = sign_webhook(secret, body)
    return hmac.compare_digest(expected, header)


# ── Auto-alert helper ─────────────────────────────────────────────────────────

def should_fire_high_risk_alert(
    itc_at_risk_inr: Decimal,
    alert_threshold_inr: Decimal = DEFAULT_ALERT_THRESHOLD_INR,
) -> bool:
    """Return True when ITC at risk exceeds the tenant alert threshold."""
    return itc_at_risk_inr > alert_threshold_inr

