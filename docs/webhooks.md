# GST-IA Webhooks Guide

GST-IA fires signed HTTP POST events to registered URLs when key events occur.

---

## Register a Webhook

### POST /webhooks
```json
{
  "url": "https://yourapp.com/webhooks/gst-ia",
  "events": ["job.completed", "high_risk_detected"],
  "secret": "your_webhook_secret",
  "alert_threshold_inr": 50000.0
}
```

**Response 201**
```json
{"webhook_id": "wh_uuid", "url": "...", "events": [...]}
```

### GET /webhooks
List webhooks for the authenticated tenant.

### DELETE /webhooks/{webhook_id}
Deregister a webhook.

---

## Event Types

| Event | Fires when |
|-------|-----------|
| `job.completed` | Analysis job finishes successfully |
| `job.failed` | Analysis job fails after retries |
| `high_risk_detected` | `itc_at_risk_inr > alert_threshold_inr` (default ₹50,000) |
| `notice.deadline` | Notice response deadline approaching (≤ 7 days) |
| `vendor.risk_change` | Vendor risk tier changes (e.g., LOW → HIGH) |

---

## Payload Format

```json
{
  "event_id": "stable-uuid-for-idempotency",
  "event": "job.completed",
  "data": {
    "job_id": "...",
    "task_type": "GSTR2B_RECONCILE",
    "itc_safe_inr": "284120.00",
    "itc_at_risk_inr": "84320.00"
  }
}
```

`event_id` is stable — retries reuse the same UUID so your receiver can deduplicate.

---

## Signature Verification

Every delivery includes `X-GST-Signature: sha256=<hex>`.

```python
import hmac, hashlib

def verify_webhook(secret: str, body: bytes, header: str) -> bool:
    expected = 'sha256=' + hmac.new(
        secret.encode(), body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, header)
```

**Always verify the signature before processing the payload.**

---

## Retry Policy

| Attempt | Delay |
|---------|-------|
| 1 | immediate |
| 2 | 30 seconds |
| 3 | 120 seconds |
| 4 | 300 seconds |

After 4 failed attempts, a `WEBHOOK_DELIVERY_FAILED` audit event is written and no further retries occur.

---

## Best Practices

- Return `2xx` within 10 seconds to acknowledge receipt.
- Use `event_id` for idempotency — deliveries may be retried.
- For `high_risk_detected`, check `data.itc_at_risk_inr` before alerting end users.
- Rotate secrets via re-registration; old registrations can coexist briefly.
