from __future__ import annotations

import hashlib
import hmac
import json
import logging
import uuid
from decimal import Decimal
from enum import StrEnum
from typing import Any, Optional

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
) -> bool:
    """Deliver a signed webhook to url. Returns True on 2xx, False otherwise.

    Does NOT retry — the caller (Celery task) handles retry with backoff.
    Raises on connection errors so Celery can retry on those too.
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

    response = http_client.post(url, content=body, headers=headers, timeout=10)
    if response.status_code < 200 or response.status_code >= 300:
        logger.warning(
            'Webhook delivery failed: event=%s url=%s status=%s',
            event, url, response.status_code,
        )
        webhook_deliveries_total.labels(event_type=str(event), status='failed').inc()
        return False
    webhook_deliveries_total.labels(event_type=str(event), status='delivered').inc()
    return True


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


# ── Celery task (importable without a running broker) ─────────────────────────

def make_deliver_webhook_task(celery_app: Any):
    """Factory: bind a Celery task to an existing app instance.

    Usage (in the FastAPI worker startup):
        from gst_ia_api.webhook_delivery import make_deliver_webhook_task
        deliver_webhook = make_deliver_webhook_task(celery_app)
    """

    @celery_app.task(bind=True, max_retries=MAX_RETRIES, name='gst_ia.deliver_webhook')
    def deliver_webhook(
        self,
        url: str,
        secret: str,
        event: str,
        data: dict,
        event_id: Optional[str] = None,
    ):
        attempt = self.request.retries   # 0-based
        try:
            success = fire_webhook(url, secret, WebhookEvent(event), data, event_id=event_id)
            if not success:
                delay = RETRY_DELAYS[attempt] if attempt < len(RETRY_DELAYS) else RETRY_DELAYS[-1]
                raise self.retry(countdown=delay)
        except self.MaxRetriesExceededError:
            logger.error('WEBHOOK_DELIVERY_FAILED: event=%s url=%s', event, url)
        except Exception as exc:
            delay = RETRY_DELAYS[attempt] if attempt < len(RETRY_DELAYS) else RETRY_DELAYS[-1]
            raise self.retry(exc=exc, countdown=delay)

    return deliver_webhook
